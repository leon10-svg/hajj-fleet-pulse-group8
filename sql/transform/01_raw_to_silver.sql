-- Data-quality validation and transformation: raw.position -> silver.position / dq.rejected_position.
-- Idempotent: classifies every raw.position row not yet present in silver.position or dq.rejected_position.
SET client_encoding = 'UTF8';

BEGIN;

-- 1. Unprocessed raw rows
CREATE TEMP TABLE tmp_unprocessed ON COMMIT DROP AS
SELECT
    r.position_id,
    r.b_id,
    r.st,
    r.dt,
    r.lt,
    r.ln,
    r.sp,
    r.ang
FROM raw.position r
WHERE NOT EXISTS (SELECT 1 FROM silver.position s WHERE s.position_id = r.position_id)
  AND NOT EXISTS (SELECT 1 FROM dq.rejected_position d WHERE d.position_id = r.position_id);

-- 2. Stage 1 structural checks (missing_field, unknown_bus, coordinate_out_of_range, zero_zero_position)
CREATE TEMP TABLE tmp_stage1 ON COMMIT DROP AS
SELECT
    u.*,
    CASE
        WHEN u.b_id IS NULL OR u.st IS NULL OR u.dt IS NULL
          OR u.lt IS NULL OR u.ln IS NULL OR u.sp IS NULL OR u.ang IS NULL
            THEN 'missing_field'
        WHEN NOT EXISTS (SELECT 1 FROM ref.bus_plan b WHERE b.b_id = u.b_id)
            THEN 'unknown_bus'
        WHEN u.lt < -90 OR u.lt > 90 OR u.ln < -180 OR u.ln > 180
          OR u.sp < 0 OR u.sp = 'NaN'::real OR u.sp = 'Infinity'::real OR u.ang < 0 OR u.ang > 359
            THEN 'coordinate_out_of_range'
        WHEN u.lt = 0 AND u.ln = 0
            THEN 'zero_zero_position'
        ELSE NULL
    END AS reject_reason
FROM tmp_unprocessed u;

INSERT INTO dq.rejected_position (position_id, reason, detail)
SELECT
    position_id,
    reject_reason,
    jsonb_build_object('b_id', b_id, 'st', st, 'dt', dt, 'lt', lt, 'ln', ln, 'sp', sp, 'ang', ang)
FROM tmp_stage1
WHERE reject_reason IS NOT NULL;

-- 3. Skewed clock detection on structurally valid records:
--    Compare each bus's median (st - dt) across its reports against the fleet-wide median (st - dt),
--    plus flag any record whose device clock dt is > 5 seconds ahead of server send time st.
CREATE TEMP TABLE tmp_bus_lag ON COMMIT DROP AS
WITH valid_rows AS (
    SELECT position_id, b_id, st, dt, (st - dt) AS lag_ms
    FROM tmp_stage1
    WHERE reject_reason IS NULL
),
fleet_stats AS (
    SELECT COALESCE(percentile_cont(0.5) WITHIN GROUP (ORDER BY lag_ms), 500.0) AS fleet_median_lag
    FROM valid_rows
),
bus_stats AS (
    SELECT
        b_id,
        COUNT(*) AS n_reports,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY lag_ms) AS bus_median_lag
    FROM valid_rows
    GROUP BY b_id
)
SELECT
    bs.b_id,
    bs.n_reports,
    bs.bus_median_lag,
    fs.fleet_median_lag,
    (
        (bs.n_reports >= 5 AND ABS(bs.bus_median_lag - fs.fleet_median_lag) > 15000.0)
        OR bs.bus_median_lag < -5000.0
    ) AS is_skewed_bus
FROM bus_stats bs
CROSS JOIN fleet_stats fs;

-- Persist the definitive run assignment after all status snapshots have arrived.
-- Initial ingester guesses may be NULL until the new run's status is polled.
CREATE TEMP TABLE tmp_run_windows ON COMMIT DROP AS
SELECT DISTINCT ON (window_start) runs,window_start,speed_factor
FROM raw.sim_status WHERE runs>0 AND window_start IS NOT NULL AND speed_factor>0
ORDER BY window_start,status_id DESC;
CREATE UNIQUE INDEX ON tmp_run_windows(window_start);
UPDATE raw.position r SET run_no = (
 SELECT w.runs FROM tmp_run_windows w WHERE w.window_start<=r.dt
 ORDER BY w.window_start DESC LIMIT 1
) WHERE r.dt IS NOT NULL;

-- 4. Resolve simulation run (latest raw.sim_status with window_start <= dt) and apply rules 5-9
CREATE TEMP TABLE tmp_stage2 ON COMMIT DROP AS
WITH valid_s1 AS (
    SELECT
        s1.position_id,
        s1.b_id,
        s1.st,
        s1.dt,
        s1.lt,
        s1.ln,
        s1.sp,
        s1.ang,
        bl.is_skewed_bus,
        bl.bus_median_lag,
        bl.fleet_median_lag
    FROM tmp_stage1 s1
    JOIN tmp_bus_lag bl ON bl.b_id = s1.b_id
    WHERE s1.reject_reason IS NULL
),
with_run AS (
    SELECT
        v.*,
        rs.runs AS matched_run_no,
        rs.window_start,
        rs.speed_factor
    FROM valid_s1 v
    LEFT JOIN LATERAL (
        SELECT s.runs, s.window_start, s.speed_factor
        FROM tmp_run_windows s
        WHERE s.window_start <= v.dt
        ORDER BY s.window_start DESC
        LIMIT 1
    ) rs ON true
),
with_seq AS (
    SELECT
        wr.*,
        ROW_NUMBER() OVER (PARTITION BY wr.b_id, wr.dt ORDER BY wr.position_id ASC) AS dup_rn,
        EXISTS (
            SELECT 1 FROM silver.position sp
            WHERE sp.b_id = wr.b_id AND sp.dt = wr.dt
        ) AS exists_in_silver
    FROM with_run wr
),
with_order AS (
    SELECT
        ws.*,
        MAX(ws.dt) FILTER (WHERE NOT ws.is_skewed_bus AND ws.matched_run_no IS NOT NULL
            AND ws.st-ws.dt BETWEEN -5000 AND 30000 AND ws.dup_rn=1 AND NOT ws.exists_in_silver) OVER (
            PARTITION BY ws.b_id, ws.matched_run_no
            ORDER BY ws.position_id ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
        ) AS prev_batch_max_dt,
        (SELECT MAX(sp.dt) FROM silver.position sp WHERE sp.b_id = ws.b_id AND sp.run_no=ws.matched_run_no) AS prev_silver_max_dt
    FROM with_seq ws
)
SELECT
    position_id,
    b_id,
    matched_run_no AS run_no,
    st,
    dt,
    CASE
        WHEN matched_run_no IS NOT NULL THEN
            to_timestamp((window_start + (dt - window_start) * speed_factor) / 1000.0)
        ELSE NULL
    END AS sim_ts,
    lt,
    ln,
    sp,
    ang,
    bus_median_lag,
    fleet_median_lag,
    CASE
        WHEN is_skewed_bus OR (st - dt) < -5000 THEN 'skewed_clock'
        WHEN matched_run_no IS NULL THEN 'no_matching_run'
        WHEN dup_rn > 1 OR exists_in_silver THEN 'duplicate_or_repeated_key'
        WHEN (st - dt) > 30000 THEN 'late_arrival'
        WHEN dt < GREATEST(
            COALESCE(prev_batch_max_dt, dt),
            COALESCE(prev_silver_max_dt, dt)
        ) THEN 'out_of_order'
        ELSE NULL
    END AS reject_reason
FROM with_order;

INSERT INTO dq.rejected_position (position_id, reason, detail)
SELECT
    position_id,
    reject_reason,
    jsonb_build_object(
        'b_id', b_id,
        'st', st,
        'dt', dt,
        'lag_ms', st - dt,
        'bus_median_lag_ms', round(bus_median_lag::numeric, 1),
        'fleet_median_lag_ms', round(fleet_median_lag::numeric, 1)
    )
FROM tmp_stage2
WHERE reject_reason IS NOT NULL;

-- 5. Impossible jump check (rule 10) using LAG and ST_DistanceSphere in simulated time.
--    Threshold: 140 km/h (urban/inter-site Hajj coach routes average ~25-45 km/h;
--    a 5 km GPS jump over 5-10 s wall time at 10x sim speed implies 180-360 km/h).
--    Walk in timestamp order and advance the anchor ONLY on accepted points.
--    First point is unverified; a bad initial anchor remains a known limitation.
CREATE TEMP TABLE tmp_silver_cand ON COMMIT DROP AS
SELECT position_id,b_id,run_no,st,dt,sim_ts,lt,ln,sp,ang,
       ST_SetSRID(ST_MakePoint(ln,lt),4326) AS geom
FROM tmp_stage2 WHERE reject_reason IS NULL;
CREATE INDEX ON tmp_silver_cand(b_id,run_no,sim_ts);
CREATE UNIQUE INDEX ON tmp_silver_cand(position_id);
-- LAG supplies a fast diagnostic; the accepted-anchor walk makes the final decision.
CREATE TEMP TABLE tmp_jump_input ON COMMIT DROP AS
SELECT c.*, LAG(sim_ts) OVER w AS previous_candidate_ts,
       LAG(geom) OVER w AS previous_candidate_geom
FROM tmp_silver_cand c WINDOW w AS (PARTITION BY b_id,run_no ORDER BY sim_ts,position_id);
DO $$
DECLARE
    c record; anchor_geom geometry; anchor_ts timestamptz;
    last_bus bigint; last_run integer; gap_s double precision; dist_m double precision;
BEGIN
    FOR c IN SELECT * FROM tmp_jump_input ORDER BY b_id,run_no,sim_ts,position_id LOOP
        IF last_bus IS DISTINCT FROM c.b_id OR last_run IS DISTINCT FROM c.run_no THEN
            anchor_geom := NULL; anchor_ts := NULL;
            SELECT geom,sim_ts INTO anchor_geom,anchor_ts FROM silver.position
            WHERE b_id=c.b_id AND run_no=c.run_no AND sim_ts<c.sim_ts
            ORDER BY sim_ts DESC LIMIT 1;
            last_bus := c.b_id; last_run := c.run_no;
        END IF;
        gap_s := EXTRACT(EPOCH FROM c.sim_ts-anchor_ts);
        dist_m := ST_DistanceSphere(c.geom,anchor_geom);
        IF gap_s > 0 AND dist_m/gap_s*3.6 > 140 THEN
            INSERT INTO dq.rejected_position(position_id,reason,detail)
            VALUES(c.position_id,'impossible_jump',jsonb_build_object('dist_m',dist_m,'gap_s',gap_s,'implied_kmh',dist_m/gap_s*3.6));
            DELETE FROM tmp_silver_cand WHERE position_id=c.position_id;
        ELSE
            anchor_geom := c.geom; anchor_ts := c.sim_ts;
        END IF;
    END LOOP;
END $$;

-- 6. Load surviving clean rows into silver.position
INSERT INTO silver.position (
    position_id, b_id, run_no, st, dt, sim_ts, lt, ln, sp, ang, geom
)
SELECT
    position_id, b_id, run_no, st, dt, sim_ts, lt, ln, sp, ang, geom
FROM tmp_silver_cand
;

COMMIT;
