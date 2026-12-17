SET TIME ZONE 'UTC';
CREATE OR REPLACE VIEW raw.ingestion_by_minute AS
WITH bounds AS (
 SELECT min(COALESCE(received_at,ingested_at)) AS lo,
        max(COALESCE(received_at,ingested_at)) AS hi FROM raw.position
), minutes AS (
 SELECT generate_series(date_trunc('minute',lo),date_trunc('minute',hi),interval '1 minute') AS minute_utc FROM bounds
), actual AS (
 SELECT date_trunc('minute',COALESCE(received_at,ingested_at)) AS minute_utc, count(*) AS actual_records
 FROM raw.position GROUP BY 1
), polls AS (
 SELECT polled_at AS a, lead(polled_at) OVER(ORDER BY polled_at,status_id) AS b,
 active_buses, running, NULLIF(payload #>> '{reporting,meanSec}','')::numeric AS mean_sec
 FROM raw.sim_status
), exposure AS (
 SELECT m.minute_utc, p.active_buses,p.mean_sec,p.running,
 extract(epoch FROM least(p.b,m.minute_utc+interval '1 minute',bounds.hi)-greatest(p.a,m.minute_utc,bounds.lo)) AS seconds
 FROM minutes m CROSS JOIN bounds JOIN polls p ON p.a < least(m.minute_utc+interval '1 minute',bounds.hi)
 AND p.b > greatest(m.minute_utc,bounds.lo) AND p.b-p.a <= interval '130 seconds'
), totals AS (
 SELECT minute_utc, sum(seconds) AS covered_seconds,
 sum(seconds*active_buses)/nullif(sum(seconds),0) AS avg_active_buses,
 sum(CASE WHEN NOT running THEN 0 WHEN mean_sec>0 THEN seconds*active_buses/mean_sec END) AS expected,
 bool_and(NOT running OR (coalesce(mean_sec,0)>0 AND active_buses IS NOT NULL)) AS rate_known
 FROM exposure WHERE seconds>0 GROUP BY 1
)
SELECT m.minute_utc, coalesce(a.actual_records,0) AS actual_records,
 round(t.avg_active_buses,1) AS avg_active_buses,
 CASE WHEN t.rate_known AND t.covered_seconds >= extract(epoch FROM least(m.minute_utc+interval '1 minute',bounds.hi)-greatest(m.minute_utc,bounds.lo))-0.001 THEN round(t.expected) END AS expected_records_per_min,
 CASE WHEN t.rate_known AND t.covered_seconds >= extract(epoch FROM least(m.minute_utc+interval '1 minute',bounds.hi)-greatest(m.minute_utc,bounds.lo))-0.001 THEN round(100.0*coalesce(a.actual_records,0)/nullif(t.expected,0),1) END AS pct_expected,
 round(t.covered_seconds,1) AS covered_seconds
FROM minutes m CROSS JOIN bounds LEFT JOIN actual a USING(minute_utc) LEFT JOIN totals t USING(minute_utc);

SELECT * FROM raw.ingestion_by_minute ORDER BY minute_utc;

-- Audit and completeness evidence. A counter delta is meaningful only on one simulator process.
SELECT count(*) AS batches, coalesce(sum(row_count),0) AS audited_rows,
 min(batch_time) AS first_batch, max(batch_time) AS last_batch FROM raw.load_audit;
