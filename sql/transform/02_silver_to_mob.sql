-- Build MobilityDB trajectories (EPSG:32637) and per-plan zone visit events.
SET client_encoding = 'UTF8';

BEGIN;

TRUNCATE TABLE mob.zone_visit, mob.bus_run RESTART IDENTITY;

-- 1. Build one MobilityDB trajectory per bus per run in UTM Zone 37N (EPSG:32637).
-- Split at six normal report intervals (30s wall time at a 5s cadence).
-- A 120s wall-clock dropout exceeds this threshold. Adjust per recorded run speed.
INSERT INTO mob.bus_run (b_id, run_no, traj)
SELECT
    p.b_id,
    p.run_no,
    transform(
        tgeompointSeqSetGaps(
            array_agg(tgeompoint(geom, sim_ts) ORDER BY sim_ts),
            maxt => make_interval(secs => 30 * coalesce(max(rs.speed_factor),10))
        ),
        32637
    ) AS traj
FROM silver.position p
LEFT JOIN (SELECT DISTINCT ON (runs) runs,speed_factor
           FROM raw.sim_status WHERE speed_factor>0 ORDER BY runs,status_id DESC) rs
 ON rs.runs=p.run_no
GROUP BY p.b_id,p.run_no;

ANALYZE mob.bus_run;

-- 2. Zone events: join each bus only to its own plan's zones (within 30 m buffer).
INSERT INTO mob.zone_visit (b_id, run_no, zone_id, role, enter_time, exit_time, dwell)
WITH inside_periods AS (
    SELECT
        r.b_id,
        r.run_no,
        z.zone_id,
        pz.role,
        whenTrue(tIntersects(r.traj, ST_Buffer(z.geom_utm, 30.0))) AS periods_inside
    FROM mob.bus_run r
    JOIN ref.bus_plan bp  ON bp.b_id = r.b_id
    JOIN ref.plan_zone pz ON pz.plan_id = bp.plan_id
    JOIN ref.zone z       ON z.zone_id = pz.zone_id
    WHERE eDwithin(r.traj, z.geom_utm, 30.0)
),
expanded AS (
    SELECT
        b_id,
        run_no,
        zone_id,
        role,
        unnest(spans(periods_inside)) AS sp
    FROM inside_periods
    WHERE periods_inside IS NOT NULL
)
SELECT
    b_id,
    run_no,
    zone_id,
    role,
    lower(sp) AS enter_time,
    upper(sp) AS exit_time,
    duration(sp) AS dwell
FROM expanded;

ANALYZE mob.zone_visit;

COMMIT;
