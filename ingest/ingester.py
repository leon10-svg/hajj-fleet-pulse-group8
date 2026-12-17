"""Resilient WebSocket GPS stream ingester for Hajj Fleet Pulse.

Consumes frames from /ws/positions, micro-batches them into raw.position using COPY,
logs every batch to raw.load_audit, polls /status every minute into raw.sim_status,
and reconnects with exponential backoff on disconnects.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import random
import selectors
import signal
import sys
import time
from datetime import datetime, timezone
from typing import Any

import httpx
import psycopg
import websockets

DEFAULT_WS = "ws://localhost:8080/ws/positions"
DEFAULT_HTTP = "http://localhost:8080"
DEFAULT_DB = "postgresql://student:student@localhost:5432/transit"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("ingester")


class IngestState:
    def __init__(self) -> None:
        self.runs: list[tuple[int, int]] = []  # sorted (window_start_ms, run_no)
        self.finished: bool = False
        self.running: bool = False
        self.pending_faults: int | None = None
        self.finished_at: float | None = None
        self.last_nonempty_frame_at: float = time.monotonic()
        self.stop_requested: bool = False
        self.total_rows: int = 0
        self.total_batches: int = 0
        self.require_new_run: bool = False
        self.baseline_run: int | None = None
        self.seen_new_run: bool = False

    def update_run(self, run_no: int, window_start: int | None, running: bool, finished: bool) -> None:
        if run_no and window_start is not None:
            pair = (int(window_start), int(run_no))
            if pair not in self.runs:
                self.runs.append(pair)
                self.runs.sort()
        if self.baseline_run is None:
            self.baseline_run = run_no
        if run_no > self.baseline_run:
            self.seen_new_run = True
        self.running = running
        if finished and not running:
            if not self.finished:
                self.finished = True
                self.finished_at = time.monotonic()
        else:
            self.finished = False
            self.finished_at = None

    def resolve_run(self, dt_ms: int | None) -> int | None:
        if dt_ms is None or not self.runs:
            return None
        chosen: int | None = None
        for ws, rno in self.runs:
            if ws <= dt_ms:
                chosen = rno
            else:
                break
        return chosen


def _as_int(v: Any) -> int | None:
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _as_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


async def flush_batch(
    conn: psycopg.AsyncConnection,
    buffer: list[tuple[Any, ...]],
    state: IngestState,
) -> None:
    if not buffer:
        return
    sts = [row[1] for row in buffer if row[1] is not None]
    first_st = min(sts) if sts else None
    last_st = max(sts) if sts else None
    batch_time = datetime.now(timezone.utc)

    async with conn.transaction():
        async with conn.cursor() as cur:
            async with cur.copy(
                "COPY raw.position (b_id, st, dt, lt, ln, sp, ang, run_no, payload, received_at) FROM STDIN"
            ) as copy:
                for row in buffer:
                    await copy.write_row(row)
            await cur.execute(
                """
                INSERT INTO raw.load_audit (batch_time, row_count, first_st, last_st)
                VALUES (%s, %s, %s, %s)
                """,
                (batch_time, len(buffer), first_st, last_st),
            )
    state.total_rows += len(buffer)
    state.total_batches += 1
    buffer.clear()


async def poll_status_once(
    http_client: httpx.AsyncClient,
    db_dsn: str,
    state: IngestState,
) -> dict[str, Any] | None:
    try:
        resp = await http_client.get("/status")
        resp.raise_for_status()
        s = resp.json()
        async with await psycopg.AsyncConnection.connect(
            db_dsn, options="-c client_encoding=UTF8", autocommit=True
        ) as conn:
            await conn.execute(
                """
                INSERT INTO raw.sim_status (
                    running, finished, runs, window_start, window_end, run_end,
                    speed_factor, active_buses, run_buses, sim_now, reports_sent, payload
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                """,
                (
                    bool(s.get("running", False)),
                    bool(s.get("finished", False)),
                    int(s.get("runs", 0)),
                    _as_int(s.get("windowStart")),
                    _as_int(s.get("windowEnd")),
                    _as_int(s.get("runEnd")),
                    _as_float(s.get("speedFactor")),
                    _as_int(s.get("activeBuses")),
                    _as_int(s.get("runBuses")),
                    _as_int(s.get("simNow")),
                    _as_int(s.get("reportsSent")),
                    json.dumps(s, ensure_ascii=False),
                ),
            )
        state.pending_faults = _as_int((s.get("faults") or {}).get("pending"))
        state.update_run(
            int(s.get("runs", 0)),
            _as_int(s.get("windowStart")),
            bool(s.get("running", False)),
            bool(s.get("finished", False)),
        )
        log.info(
            "Status poll: runs=%s running=%s finished=%s activeBuses=%s reportsSent=%s",
            s.get("runs"),
            s.get("running"),
            s.get("finished"),
            s.get("activeBuses"),
            s.get("reportsSent"),
        )
        return s
    except Exception as exc:
        log.warning("Failed to poll /status: %s", exc)
        return None


async def ws_consumer(
    ws_url: str,
    http_url: str,
    token: str | None,
    db_dsn: str,
    batch_seconds: float,
    batch_size: int,
    finish_grace: float,
    keep_waiting: bool,
    state: IngestState,
) -> None:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    full_ws_url = ws_url
    backoff = 1.0
    max_backoff = 30.0
    buffer: list[tuple[Any, ...]] = []
    last_flush = time.monotonic()
    last_idle_check = time.monotonic()
    last_poll = 0.0

    async with httpx.AsyncClient(base_url=http_url.rstrip("/"), headers=headers, timeout=10.0) as http_client:
        while not state.stop_requested:
            try:
                async with await psycopg.AsyncConnection.connect(
                    db_dsn, options="-c client_encoding=UTF8", autocommit=True
                ) as conn:
                    log.info("Connecting to WebSocket %s", ws_url)
                    async with websockets.connect(
                        full_ws_url,
                        additional_headers=headers if headers else None,
                        ping_interval=20,
                        ping_timeout=20,
                        max_size=16 * 1024 * 1024,
                    ) as ws:
                        log.info("WebSocket connected")
                        status = await poll_status_once(http_client, db_dsn, state)
                        if status is None:
                            raise RuntimeError("Cannot establish initial status snapshot")
                        last_poll = time.monotonic()
                        log.info("CAPTURE READY")
                        backoff = 1.0
                        last_flush = time.monotonic()

                        while not state.stop_requested:
                            try:
                                raw_msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                            except asyncio.TimeoutError:
                                raw_msg = None

                            now = time.monotonic()
                            if raw_msg is not None:
                                frame = json.loads(raw_msg)
                                positions = frame.get("positions") or {}
                                if positions:
                                    state.last_nonempty_frame_at = now
                                    for _, rec in positions.items():
                                        dt_ms = _as_int(rec.get("dt"))
                                        row = (
                                            _as_int(rec.get("bId")),
                                            _as_int(rec.get("st")),
                                            dt_ms,
                                            _as_float(rec.get("lt")),
                                            _as_float(rec.get("ln")),
                                            _as_float(rec.get("sp")),
                                            _as_int(rec.get("ang")),
                                            state.resolve_run(dt_ms),
                                            json.dumps(rec, ensure_ascii=False, separators=(",", ":")),
                                            datetime.now(timezone.utc),
                                        )
                                        buffer.append(row)
                                else:
                                    # Check /status if we've seen empty frames for > 5s (to detect end quickly)
                                    if (now - state.last_nonempty_frame_at > 5.0) and (now - last_idle_check > 5.0):
                                        last_idle_check = now
                                        await poll_status_once(http_client, db_dsn, state)

                            if now-last_poll >= state.status_interval:
                                await poll_status_once(http_client, db_dsn, state)
                                last_poll = now
                            if buffer and (len(buffer) >= batch_size or (now - last_flush) >= batch_seconds):
                                try:
                                    await flush_batch(conn, buffer, state)
                                    last_flush = now
                                except psycopg.OperationalError as db_err:
                                    log.warning("DB operational error during flush, reconnecting DB: %s", db_err)
                                    raise

                            if not keep_waiting and state.finished and (not state.require_new_run or state.seen_new_run):
                                since_empty = now - state.last_nonempty_frame_at
                                since_finish = now - (state.finished_at or now)
                                # The simulator releases delayed faults even after finished=true.
                                # For read-only servers that hide pending counts, allow 310s.
                                required = max(finish_grace, 310.0) if state.pending_faults is None else finish_grace
                                if state.pending_faults in (None, 0) and since_empty >= finish_grace and since_finish >= required:
                                    if buffer:
                                        await flush_batch(conn, buffer, state)
                                    log.info(
                                        "Run finished and grace window (%.1fs) elapsed with no positions. Total rows=%d batches=%d.",
                                        finish_grace,
                                        state.total_rows,
                                        state.total_batches,
                                    )
                                    await poll_status_once(http_client, db_dsn, state)
                                    state.stop_requested = True
                                    return
                        if buffer:
                            await flush_batch(conn, buffer, state)

            except (websockets.WebSocketException, OSError, psycopg.Error, asyncio.TimeoutError) as exc:
                if state.stop_requested:
                    break
                delay = min(max_backoff, backoff) * random.uniform(0.8, 1.2)
                log.warning("Stream/DB disconnected (%s); reconnecting in %.2fs", exc, delay)
                await asyncio.sleep(delay)
                backoff = min(max_backoff, backoff * 2)
            except Exception as exc:
                if state.stop_requested:
                    break
                delay = min(max_backoff, backoff)
                log.exception("Unexpected ingester error (%s); retrying in %.2fs", exc, delay)
                await asyncio.sleep(delay)
                backoff = min(max_backoff, backoff * 2)


async def run_ingester(args: argparse.Namespace) -> None:
    async with await psycopg.AsyncConnection.connect(args.db_dsn, autocommit=True) as check:
        cur = await check.execute("SELECT to_regclass('raw.position'), to_regclass('raw.sim_status'), to_regclass('raw.load_audit')")
        if not all(await cur.fetchone()):
            raise SystemExit("Missing database tables. Run python tools/run_pipeline.py --prepare-only first.")
    state = IngestState()
    state.require_new_run = args.wait_new_run
    state.status_interval = args.status_interval
    loop = asyncio.get_running_loop()

    def _handle_sig() -> None:
        log.info("Shutdown signal received, stopping...")
        state.stop_requested = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _handle_sig)
        except NotImplementedError:
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(_handle_sig))

    consumer = asyncio.create_task(
        ws_consumer(
            args.ws_url,
            args.http_url,
            args.token,
            args.db_dsn,
            args.batch_seconds,
            args.batch_size,
            args.finish_grace,
            args.keep_waiting,
            state,
        )
    )

    try:
        await consumer
    finally:
        state.stop_requested = True



def main() -> None:
    ap = argparse.ArgumentParser(description="Hajj Fleet Pulse WebSocket GPS ingester.")
    ap.add_argument("--ws-url", default=os.environ.get("SIM_WS_URL", DEFAULT_WS))
    ap.add_argument("--http-url", default=os.environ.get("SIM_HTTP_URL", DEFAULT_HTTP))
    ap.add_argument("--db-dsn", default=os.environ.get("DB_DSN", DEFAULT_DB))
    ap.add_argument("--token", default=os.environ.get("API_TOKEN") or None)
    ap.add_argument("--batch-seconds", type=float, default=1.5)
    ap.add_argument("--batch-size", type=int, default=500)
    ap.add_argument("--status-interval", type=float, default=60.0)
    ap.add_argument("--finish-grace", type=float, default=10.0)
    ap.add_argument("--keep-waiting", action="store_true", help="Keep waiting after finished=true instead of exiting.")
    ap.add_argument("--wait-new-run", action="store_true", help="Ignore a previously finished run until a new run number is seen; connect before start")
    args = ap.parse_args()
    if sys.platform == "win32":
        asyncio.run(
            run_ingester(args),
            loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()),
        )
    else:
        asyncio.run(run_ingester(args))


if __name__ == "__main__":
    main()
