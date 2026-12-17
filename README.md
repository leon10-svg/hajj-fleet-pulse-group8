# Hajj Fleet Pulse — CEN2901 Data Engineering
Umm Al-Qura University · Term 481 · Bus Tracking Data Platform

The complete implementation of the four milestones in the course handout is included. This repository uses the provided simulator and reference CSVs, not fabricated GPS data. A **real capture and benchmark are required** before submitting measured results. The PDF initially marks results pending; it is generated again from actual exports.

## Quick start (macOS / Windows / Linux)
Requirements: Docker Desktop with Compose v2 and Python 3.12+. On Apple Silicon the course MobilityDB image runs under amd64 emulation. Ensure TCP ports 5432 and 8080 are free (stop competing Compose projects without deleting their volumes). Open a terminal in this repository.

**macOS / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r ingest/requirements.txt -r tools/requirements.txt
python tools/run_local.py
```
**Windows PowerShell**
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r ingest/requirements.txt -r tools/requirements.txt
.\.venv\Scripts\python.exe tools/run_local.py
```
This performs a one-plan smoke test: build the simulator and database, wait for readiness, initialize schemas and tables, load reference data, start the ingester, start the simulator only after the connection/status poll succeeds, wait for completion and delayed records, transform, benchmark, export CSVs, validate the local fault log, and generate the PDF. It may take time. For all 57 plans run `python tools/run_local.py --full --project hajjfleetfull` on a **new isolated database and output folder** after archiving the previous results and stopping the previous stack. The runner refuses to mix captures.

**Local development is not the required graded shared run.** The full instructor feed takes roughly two hours; its actual time and completeness depend on simulator speed and the connection. The local stack is left running for inspection. Stop it without destroying data: `docker compose -p hajjfleetfinal down`.

## Graded shared simulator
Obtain the actual HTTP and WebSocket addresses, scheduled start and read token (if needed) from the instructor. Ask for the same run's truth log. Do not send POST/PUT to the shared server. Before any run use a separate fresh database (the normalized schema is not a migration of the old build).

1. Stop the local stack, preserving its database volume. Archive old results/ and logs/ in a private folder.
2. Start only the database: `docker compose -p hajjfleetgraded up -d db`. Wait for PostgreSQL to accept connections.
3. Set these environment variables with your **real** addresses (Bash syntax below, PowerShell uses `$env:SIM_HTTP_URL = '...'` etc.).
   ```bash
   export SIM_HTTP_URL='https://ACTUAL_INSTRUCTOR_HOST'
   export SIM_WS_URL='wss://ACTUAL_INSTRUCTOR_HOST/ws/positions'
   # If required: export API_TOKEN='ACTUAL_READ_TOKEN'
   python tools/run_pipeline.py --prepare-only
   python ingest/ingester.py --wait-new-run 2>&1 | tee results/capture.log
   ```
   In PowerShell use `python ingest/ingester.py --wait-new-run 2>&1 | Tee-Object results/capture.log`.
4. Connect before the scheduled start. Confirm `CAPTURE READY` and baseline status. Do not restart the host or run another consumer. Wait for the finished status, pending records/grace interval, and clean exit. If a run is already underway, arrange a fresh start; a partial capture cannot prove the entire feed was collected.
5. Transform and produce measurements:
   ```bash
   python tools/run_pipeline.py --skip-ingest --rebuild-derived
   python tools/validate_faults.py --fault-log PATH_TO_MATCHING_TRUTH_LOG --run ACTUAL_RUN_NUMBER
   python tools/make_report.py
   ```
   Replace both placeholders; the actual run number appears in `results/run_status.csv`. If no truth log is available, skip the validation command and disclose this limitation.
6. Inspect `docs/report.pdf`, `results/`, `docs/charts/`, and `docs/DEMO_RUNBOOK.md`. Verify raw count = batch audit count = accepted + rejected; compare status reportsSent delta and wall-clock minute coverage, note reconnections and gaps; review actual query plans and fault-match findings. A complete count agreement is necessary but not sufficient for proof of coverage.

## What each stage does
| Stage | Main files | Deliverables |
|---|---|---|
| 1 Ingestion | ingest/ingester.py, ingest/load_ref.py, sql/00-init.sql, sql/ddl/01_raw_tables.sql | Original JSON, batches, status, audit, minute rate |
| 2 Reference + DQ | sql/ddl/02_ref_3nf_tables.sql, sql/ddl/03_silver_dq_mob_tables.sql, sql/transform/00_stg_to_ref.sql, 01_raw_to_silver.sql | 3NF schema, ER diagram, hour-by-rule rejection report |
| 3 Mobility | sql/transform/02_silver_to_mob.sql | EPSG:32637 temporal trajectories, zone enter/exit/dwell |
| 4 Analytics | sql/analytics/, tools/benchmark_indexes.py, tools/make_report.py | Bus/plan speeds, five slowest and dwell, fair index timings, report |

The ingester preserves raw rows even when fields are invalid; DQ keeps one primary reason per rejected row. Transformations rebuild derived tables after ingestion. They never delete raw data. `--prepare-only` explicitly runs 00-init and every DDL script even when a Docker volume already exists; running the ingester alone without them will fail clearly rather than looping on missing tables.

The report uses actual result CSVs, not example values. The 10-minute demo is in docs/DEMO_RUNBOOK.md. Query benchmarks preserve the original uniqueness constraint by rolling back index modifications; the fourth partial-index test is supplementary. Do not run the benchmark during ingestion.

## Validation and attribution
See docs/VALIDATION.md for checks actually executed and remaining checks. The course-provided simulator and data are preserved from the existing corrected project package. ChatGPT assisted in reviewing and correcting the implementation, automating execution, generating the ER diagram and report, and documenting usage. All graded metrics must come from actual executions with verified source data. Every team member should be able to explain the code and SQL.

## Submitted local capture (17 December 2026)

This package contains real measured results from a full local simulator run;
the team reported that no shared simulator was available. The course handout
asks for shared capture when available, so local acceptance is for the
instructor to confirm. See docs/RECOVERY.md for the duplicate-client recovery,
one-record discrepancy, and reconstructed audit. The original database and
backup are preserved on the team machine (not bundled). The archived measured
exports in results/ are not a fresh empty working directory: copy them to
a safe location before performing another capture and use a new Compose project.
