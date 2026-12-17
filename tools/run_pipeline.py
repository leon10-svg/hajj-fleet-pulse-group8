#!/usr/bin/env python3
"""End-to-end pipeline runner once `docker compose up -d --build` is running.

Executes:
1. DDL scripts (01_raw_tables.sql, 02_ref_3nf_tables.sql, 03_silver_dq_mob_tables.sql)
2. Reference data loader (ingest/load_ref.py)
3. WebSocket ingester (ingest/ingester.py) until feed finishes
4. Transformations (01_raw_to_silver.sql, 02_silver_to_mob.sql)
5. Analytics & CSV exports (results/ingestion_by_minute.csv, results/slowest_plans.csv,
   results/dq_summary.csv, results/zone_dwell_slowest_plans.csv)
6. Index benchmark (tools/benchmark_indexes.py)
7. Chart generation (tools/make_results_charts.py)
"""
from __future__ import annotations

import argparse
import csv
import os
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = "postgresql://student:student@localhost:5432/transit"
DEFAULT_HTTP = "http://localhost:8080"
DEFAULT_WS = "ws://localhost:8080/ws/positions"


def run_sql_file(conn: psycopg.Connection, path: Path) -> None:
    sql_text = path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql_text)
    conn.commit()
    print(f"[OK] Executed {path.relative_to(ROOT_DIR)}")


def export_query_csv(conn: psycopg.Connection, sql: str, out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with conn.cursor() as cur:
        cur.execute(sql)
        cols = [desc.name for desc in (cur.description or [])]
        rows = cur.fetchall()
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(cols)
        writer.writerows(rows)
    print(f"[OK] Exported {len(rows)} rows to {out_path.relative_to(ROOT_DIR)}")
    return len(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the complete Hajj Fleet Pulse pipeline.")
    ap.add_argument("--db-dsn", default=os.environ.get("DB_DSN", DEFAULT_DB))
    ap.add_argument("--http-url", default=os.environ.get("SIM_HTTP_URL", DEFAULT_HTTP))
    ap.add_argument("--ws-url", default=os.environ.get("SIM_WS_URL", DEFAULT_WS))
    ap.add_argument("--token", default=os.environ.get("API_TOKEN") or None)
    ap.add_argument("--skip-ingest", action="store_true", help="Skip load_ref and ingester if raw data is already loaded.")
    ap.add_argument("--rebuild-derived", action="store_true", help="Reclassify all raw rows; clears derived tables only")
    ap.add_argument("--prepare-only", action="store_true", help="Create tables and load reference data without capturing")
    args = ap.parse_args()

    ddl_files = [
        ROOT_DIR / "sql" / "00-init.sql",
        ROOT_DIR / "sql" / "ddl" / "01_raw_tables.sql",
        ROOT_DIR / "sql" / "ddl" / "02_ref_3nf_tables.sql",
        ROOT_DIR / "sql" / "ddl" / "03_silver_dq_mob_tables.sql",
    ]
    with psycopg.connect(args.db_dsn, options="-c client_encoding=UTF8 -c timezone=UTC") as conn:
        for f in ddl_files:
            run_sql_file(conn, f)
        if conn.execute("""SELECT EXISTS(SELECT 1 FROM information_schema.columns
            WHERE table_schema='ref' AND table_name='plan' AND column_name='owner_company_id')""").fetchone()[0]:
            raise SystemExit("Old reference schema detected. Preserve old volume and use a fresh Compose project.")

    if args.prepare_only and args.skip_ingest:
        ap.error("--prepare-only and --skip-ingest are mutually exclusive")
    if not args.skip_ingest:
        token_args = ["--token", args.token] if args.token else []
        subprocess.run(
            [sys.executable, str(ROOT_DIR / "ingest" / "load_ref.py"), "--db-dsn", args.db_dsn, "--http-url", args.http_url, *token_args],
            check=True,
        )
        if args.prepare_only:
            print("[READY] Reference data loaded; start the ingester before the scheduled feed.")
            return
        subprocess.run(
            [sys.executable, str(ROOT_DIR / "ingest" / "ingester.py"), "--db-dsn", args.db_dsn, "--http-url", args.http_url, "--ws-url", args.ws_url, *token_args],
            check=True,
        )

    with psycopg.connect(args.db_dsn, options="-c client_encoding=UTF8 -c timezone=UTC") as conn:
        # The entire capture is processed as a batch. Rebuild so previous partial
        # classifications cannot bias watermark, duplicate or clock-skew detection.
        if not conn.execute("SELECT EXISTS (SELECT 1 FROM raw.position)").fetchone()[0]:
            raise SystemExit("No raw GPS records. Capture the feed before analytics.")
        conn.execute("TRUNCATE silver.position, dq.rejected_position")
        conn.commit()
        run_sql_file(conn, ROOT_DIR / "sql" / "transform" / "01_raw_to_silver.sql")
        run_sql_file(conn, ROOT_DIR / "sql" / "analytics" / "00_ingestion_report.sql")
        run_sql_file(conn, ROOT_DIR / "sql" / "transform" / "02_silver_to_mob.sql")
        run_sql_file(conn, ROOT_DIR / "sql" / "analytics" / "01_bus_speed.sql")
        conn.execute("ANALYZE silver.position")
        conn.commit()

        for filename, query in {
            "bus_speed.csv": "SELECT * FROM dw.bus_speed ORDER BY b_id,run_no",
            "plan_speed.csv": "SELECT * FROM dw.plan_speed ORDER BY avg_kmh NULLS LAST, plan_id,run_no",
            "load_audit.csv": "SELECT * FROM raw.load_audit ORDER BY batch_id",
            "dq_by_hour.csv": "SELECT * FROM dq.summary ORDER BY hour_utc,reason",
        }.items():
            export_query_csv(conn, query, ROOT_DIR / "results" / filename)
        export_query_csv(
            conn,
            """
            SELECT * FROM raw.ingestion_by_minute ORDER BY minute_utc
            """,
            ROOT_DIR / "results" / "ingestion_by_minute.csv",
        )
        export_query_csv(
            conn,
            """
            SELECT plan_id, company_name, plan_type_name, phase, run_no,
                   tracked_buses, planned_buses, avg_kmh, avg_km
            FROM dw.plan_speed
            WHERE avg_kmh IS NOT NULL
            ORDER BY avg_kmh ASC, plan_id,run_no
            LIMIT 5
            """,
            ROOT_DIR / "results" / "slowest_plans.csv",
        )
        export_query_csv(conn, "SELECT * FROM dw.slowest_zone_dwell ORDER BY avg_kmh,plan_id,run_no", ROOT_DIR / "results" / "zone_dwell_slowest_plans.csv")
        export_query_csv(conn, "SELECT (SELECT count(*) FROM raw.position) AS raw_rows,(SELECT coalesce(sum(row_count),0) FROM raw.load_audit) AS audited_rows,(SELECT count(*) FROM silver.position) AS accepted_rows,(SELECT count(*) FROM dq.rejected_position) AS rejected_rows,(SELECT count(*) FROM mob.bus_run) AS trajectories,(SELECT count(*) FROM mob.zone_visit) AS zone_visits", ROOT_DIR / "results" / "capture_counts.csv")
        export_query_csv(conn, "SELECT status_id,polled_at,runs,window_start,running,finished,active_buses,reports_sent,payload FROM raw.sim_status ORDER BY status_id", ROOT_DIR / "results" / "run_status.csv")
        raw_n, audit_n, silver_n, reject_n = conn.execute(
            "SELECT (SELECT count(*) FROM raw.position), (SELECT coalesce(sum(row_count),0) FROM raw.load_audit), (SELECT count(*) FROM silver.position), (SELECT count(*) FROM dq.rejected_position)").fetchone()
        if raw_n != audit_n or raw_n != silver_n + reject_n:
            raise RuntimeError(f"Capture reconciliation failed: raw={raw_n}, audit={audit_n}, silver={silver_n}, rejected={reject_n}")
        export_query_csv(
            conn,
            """
            SELECT reason, COUNT(*) AS rejected_rows,
                   ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER(), 0), 2) AS pct_of_rejections,
                   MIN(rejected_at) AS first_seen, MAX(rejected_at) AS last_seen
            FROM dq.rejected_position
            GROUP BY reason
            ORDER BY rejected_rows DESC, reason
            """,
            ROOT_DIR / "results" / "dq_summary.csv",
        )

    subprocess.run(
        [sys.executable, str(ROOT_DIR / "tools" / "benchmark_indexes.py"), "--dsn", args.db_dsn],
        check=True,
    )
    subprocess.run(
        [sys.executable, str(ROOT_DIR / "tools" / "make_results_charts.py")],
        check=True,
    )
    subprocess.run([sys.executable, str(ROOT_DIR / "tools" / "make_report.py")], check=True)
    print("[DONE] Pipeline, exports, benchmarks, charts and report complete.")


if __name__ == "__main__":
    main()
