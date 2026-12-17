-- Manual illustrative SQL only; use tools/benchmark_indexes.py for isolated five-run measurements.
-- Milestone 4 Question 2: Indexes and query performance on silver.position.
-- Runs inside a rolled-back transaction so existing constraints/indexes on silver.position remain untouched.
SET client_encoding = 'UTF8';

\pset pager off
\timing on

-- Inspect existing indexes on silver.* before benchmarking
\di silver.*

-- Select deterministic target parameters outside the timed queries so InitPlan scans do not distort results
SELECT b_id AS target_b_id, run_no AS target_run_no
FROM silver.position
GROUP BY b_id, run_no
ORDER BY COUNT(*) DESC, b_id
LIMIT 1 \gset

SELECT zone_id AS target_gate_id
FROM ref.zone
WHERE zone_kind = 'entrance'
ORDER BY zone_id
LIMIT 1 \gset

BEGIN;

-- Drop the constraint-created UNIQUE index (b_id, run_no, sim_ts) so the "without index"
-- measurement starts cleanly with no supporting index for any of the three queries.
ALTER TABLE silver.position DROP CONSTRAINT IF EXISTS uq_silver_position_bus_run_ts;

-- ============================================================================
-- BASELINE: WITHOUT INDEXES
-- ============================================================================

-- Query A: Reports of one bus in one run, in time order
EXPLAIN (ANALYZE, BUFFERS)
SELECT position_id, b_id, run_no, sim_ts, lt, ln, sp, ang
FROM silver.position
WHERE b_id = :target_b_id
  AND run_no = :target_run_no
ORDER BY sim_ts;

-- Query B: Buses that reported within 200 m of one entrance gate (spatial query in meters)
EXPLAIN (ANALYZE, BUFFERS)
SELECT DISTINCT p.b_id
FROM silver.position p
JOIN ref.zone z ON z.zone_id = :target_gate_id
WHERE ST_DWithin(ST_Transform(p.geom, 32637), z.key_point_utm, 200.0);

-- Query C: Number of reports per bus with speed above 5 km/h
EXPLAIN (ANALYZE, BUFFERS)
SELECT b_id, COUNT(*) AS moving_reports
FROM silver.position
WHERE sp > 5.0
GROUP BY b_id;

-- ============================================================================
-- CREATE INDEXES (with timing and pg_relation_size)
-- ============================================================================

CREATE INDEX idx_bench_bus_run_ts
    ON silver.position (b_id, run_no, sim_ts);

CREATE INDEX idx_bench_geom_utm_gist
    ON silver.position USING gist (ST_Transform(geom, 32637));

CREATE INDEX idx_bench_speed
    ON silver.position (sp);

ANALYZE silver.position;

SELECT
    c.relname AS index_name,
    pg_relation_size(c.oid) AS size_bytes,
    pg_size_pretty(pg_relation_size(c.oid)) AS size_pretty
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'silver'
  AND c.relkind = 'i'
ORDER BY c.relname;

-- ============================================================================
-- WITH INDEXES
-- ============================================================================

-- Query A with B-tree (b_id, run_no, sim_ts)
EXPLAIN (ANALYZE, BUFFERS)
SELECT position_id, b_id, run_no, sim_ts, lt, ln, sp, ang
FROM silver.position
WHERE b_id = :target_b_id
  AND run_no = :target_run_no
ORDER BY sim_ts;

-- Query B with GiST on ST_Transform(geom, 32637)
EXPLAIN (ANALYZE, BUFFERS)
SELECT DISTINCT p.b_id
FROM silver.position p
JOIN ref.zone z ON z.zone_id = :target_gate_id
WHERE ST_DWithin(ST_Transform(p.geom, 32637), z.key_point_utm, 200.0);

-- Query C with ordinary B-tree (sp)
EXPLAIN (ANALYZE, BUFFERS)
SELECT b_id, COUNT(*) AS moving_reports
FROM silver.position
WHERE sp > 5.0
GROUP BY b_id;

ROLLBACK;
