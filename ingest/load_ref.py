"""Load plans.csv, buses.csv, and paginated GET /buses into staging tables, then populate 3NF ref.* tables."""
from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

import httpx
import psycopg

max_int = sys.maxsize
while True:
    try:
        csv.field_size_limit(max_int)
        break
    except OverflowError:
        max_int //= 10

DEFAULT_DB = "postgresql://student:student@localhost:5432/transit"
DEFAULT_HTTP = "http://localhost:8080"
ROOT_DIR = Path(__file__).resolve().parent.parent


def load_csv_to_staging(
    conn: psycopg.Connection,
    csv_path: Path,
    table: str,
    columns: list[str],
) -> int:
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE TABLE {table};")
        copy_sql = f"COPY {table} ({', '.join(columns)}) FROM STDIN"
        count = 0
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            with cur.copy(copy_sql) as copy:
                for row in reader:
                    copy.write_row([row.get(col) or None for col in columns])
                    count += 1
    return count


def fetch_api_buses(http_url: str, token: str | None, page_size: int = 5000) -> list[dict]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    items: list[dict] = []
    offset = 0
    with httpx.Client(base_url=http_url.rstrip("/"), headers=headers, timeout=30.0) as client:
        while True:
            resp = client.get("/buses", params={"limit": page_size, "offset": offset})
            resp.raise_for_status()
            data = resp.json()
            batch = data.get("items", [])
            if not batch:
                break
            items.extend(batch)
            offset += len(batch)
            total = data.get("total", len(items))
            if offset >= total:
                break
    return items


def load_api_buses_to_staging(conn: psycopg.Connection, items: list[dict]) -> int:
    cols = [
        "bus_id_key",
        "b_id",
        "plate",
        "seats",
        "category",
        "carrier",
        "company",
        "plan_id",
        "owner_office_number",
        "plan_type",
        "phase",
        "transport_type",
        "trips",
        "synthetic",
    ]
    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE raw.stg_api_buses;")
        copy_sql = f"COPY raw.stg_api_buses ({', '.join(cols)}) FROM STDIN"
        with cur.copy(copy_sql) as copy:
            for item in items:
                copy.write_row([
                    item.get("busId"),
                    item.get("bId"),
                    item.get("plate"),
                    item.get("seats"),
                    item.get("category"),
                    item.get("carrier"),
                    item.get("company"),
                    item.get("planId"),
                    item.get("ownerOfficeNumber"),
                    item.get("planType"),
                    item.get("phase"),
                    item.get("transportType"),
                    item.get("trips"),
                    bool(item.get("synthetic", False)),
                ])
    return len(items)


def main() -> None:
    ap = argparse.ArgumentParser(description="Load CSVs and /buses into PostgreSQL staging + 3NF ref schema.")
    ap.add_argument("--db-dsn", default=os.environ.get("DB_DSN", DEFAULT_DB))
    ap.add_argument("--http-url", default=os.environ.get("SIM_HTTP_URL", DEFAULT_HTTP))
    ap.add_argument("--token", default=os.environ.get("API_TOKEN") or None)
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--transform-sql", type=Path, default=ROOT_DIR / "sql" / "transform" / "00_stg_to_ref.sql")
    ap.add_argument("--skip-transform", action="store_true", help="Only load staging tables without merging into ref.*")
    args = ap.parse_args()

    plans_csv = args.data_dir / "plans.csv"
    buses_csv = args.data_dir / "buses.csv"

    with open(plans_csv, encoding="utf-8-sig", newline="") as f:
        plan_cols = csv.DictReader(f).fieldnames or []
    with open(buses_csv, encoding="utf-8-sig", newline="") as f:
        bus_cols = csv.DictReader(f).fieldnames or []

    api_buses = fetch_api_buses(args.http_url, args.token)
    print(f"Fetched {len(api_buses)} bus-plan assignments from {args.http_url}/buses")

    with psycopg.connect(args.db_dsn, options="-c client_encoding=UTF8") as conn:
        n_plans = load_csv_to_staging(conn, plans_csv, "raw.stg_plans", plan_cols)
        n_buses = load_csv_to_staging(conn, buses_csv, "raw.stg_buses", bus_cols)
        n_api = load_api_buses_to_staging(conn, api_buses)
        conn.commit()
        print(f"Staged plans={n_plans}, buses={n_buses}, api_buses={n_api}")

        if not args.skip_transform and args.transform_sql.exists():
            sql_text = args.transform_sql.read_text(encoding="utf-8")
            with conn.cursor() as cur:
                cur.execute(sql_text)
            conn.commit()
            print(f"Executed {args.transform_sql}")


if __name__ == "__main__":
    main()
