-- Milestone 1/2: exportable evidence for ingestion volume and data quality.
-- Run after raw ingestion and raw_to_silver transformation.
SET client_encoding='UTF8';

\echo '=== INGESTION AUDIT SUMMARY ==='
SELECT COUNT(*) AS batches, COALESCE(SUM(row_count),0) AS audited_rows,
       ROUND(AVG(row_count)::numeric,1) AS mean_batch_rows,
       MIN(batch_time) AS first_batch, MAX(batch_time) AS last_batch
FROM raw.load_audit;

\echo '=== INGESTION BY MINUTE VS EXPECTED ==='
SELECT * FROM raw.ingestion_by_minute ORDER BY minute_utc;

\echo '=== DATA QUALITY COUNTS ==='
SELECT reason,COUNT(*) AS rejected_rows,
       ROUND(100.0*COUNT(*)/NULLIF(SUM(COUNT(*)) OVER(),0),2) AS pct_of_rejections,
       MIN(rejected_at) AS first_seen,MAX(rejected_at) AS last_seen
FROM dq.rejected_position GROUP BY reason ORDER BY rejected_rows DESC,reason;

\echo '=== ACCEPTED VS REJECTED ==='
SELECT (SELECT COUNT(*) FROM raw.position) AS raw_rows,
       (SELECT COUNT(*) FROM silver.position) AS accepted_rows,
       (SELECT COUNT(*) FROM dq.rejected_position) AS rejected_rows,
       ROUND(100.0*(SELECT COUNT(*) FROM dq.rejected_position)/NULLIF((SELECT COUNT(*) FROM raw.position),0),2) AS rejected_pct;
