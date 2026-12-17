# Capture Recovery

The local simulator emitted 153,685 records.
Two simultaneous WebSocket clients and earlier
capture data produced 339,659 stored records.

The original database was backed up before recovery.
A separate database, transit_recovered, was created.

The latest run was isolated using its starting timestamp.
Excess identical payload copies were removed while
retaining the estimated simulator-injected duplicates.
The load audit was reconstructed from retained records.

Recovered records: 153,684
Accepted records: 149,103
Rejected records: 4,581

One record remains unaccounted for.
All downstream analytics were rerun on the recovered data.

## Evidence and reproducibility

The server reported two WebSocket clients during 583 status polls and one
during 236 polls in the most recent live diagnostic. The current-run
307,293 raw rows consisted of 75 singletons, 150,523 distinct payloads with
two copies, and 1,543 with four copies. Retaining odd-numbered copies,
ordered by receipt time then original position ID, reconstructs an
estimated single stream of 153,684 rows while preserving likely injected
duplicates. The method cannot identify the exact original client for each
row, and one report remains unaccounted for.

Original raw rows and audit/status snapshots were copied to the recovery
schema in the database clone; the original database and backup are retained
on the team machine. The original client log reports 153,685 rows and 741
batches. The reconstructed 1,317 audit groups do not represent the original
741 batches. The SQL used is documented in
sql/recovery/01_reconstruct_local_capture.sql (with added safety checks).
It is only for the original backed-up data, not for a fresh run or the
already recovered database. No raw database dump is included in this ZIP.

Rerun the derived layers using the cloned database connection:

    export DB_DSN=postgresql://student:student@localhost:5432/transit_recovered
    python tools/run_pipeline.py --skip-ingest --rebuild-derived
    python tools/validate_faults.py --fault-log logs/faults.jsonl --run 1
    python tools/make_report.py
