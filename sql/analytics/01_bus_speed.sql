-- Milestone 4 Question 1: Bus speed, plan speed, five slowest plans, and zone-visit explanation.
SET client_encoding = 'UTF8';

-- 1. Required view on top of mob.bus_run
CREATE OR REPLACE VIEW dw.bus_speed AS
SELECT
    b_id,
    run_no,
    round((twAvg(speed(traj)) * 3.6)::numeric, 1) AS avg_kmh,
    round((length(traj) / 1000.0)::numeric, 1)    AS km
FROM mob.bus_run;

-- 2. Plan-level speed summary view
CREATE OR REPLACE VIEW dw.plan_speed AS
SELECT
    p.plan_id,
    c.company_name,
    pt.plan_type_name,
    p.phase,
    bs.run_no,
    COUNT(*)::integer                     AS tracked_buses,
    p.number_of_buses                     AS planned_buses,
    round(AVG(bs.avg_kmh)::numeric, 2)    AS avg_kmh,
    round(MIN(bs.avg_kmh)::numeric, 2)    AS min_kmh,
    round(MAX(bs.avg_kmh)::numeric, 2)    AS max_kmh,
    round(AVG(bs.km)::numeric, 2)         AS avg_km
FROM dw.bus_speed bs
JOIN ref.bus_plan bp   ON bp.b_id = bs.b_id
JOIN ref.plan p        ON p.plan_id = bp.plan_id
JOIN ref.office o      ON o.office_id = p.owner_office_id
JOIN ref.company c     ON c.company_id = o.company_id
JOIN ref.plan_type pt  ON pt.plan_type_id = p.plan_type_id
GROUP BY p.plan_id, c.company_name, pt.plan_type_name, p.phase, bs.run_no, p.number_of_buses;

-- 3. Five slowest plans
SELECT
    plan_id,
    company_name,
    plan_type_name,
    phase,
    run_no,
    tracked_buses,
    planned_buses,
    avg_kmh,
    avg_km
FROM dw.plan_speed
ORDER BY avg_kmh ASC, plan_id
LIMIT 5;

-- 4. One row per bus/run before plan aggregation. Same-zone parking uses first/last distinct visits.
CREATE OR REPLACE VIEW dw.slowest_zone_dwell AS
WITH slowest AS (
 SELECT * FROM dw.plan_speed WHERE avg_kmh IS NOT NULL ORDER BY avg_kmh,plan_id,run_no LIMIT 5
), parking AS (
 SELECT plan_id, max(zone_id) FILTER (WHERE role='get_parking') AS start_zone,
 max(zone_id) FILTER (WHERE role='set_parking') AS end_zone FROM ref.plan_zone GROUP BY plan_id
), visits AS (
 SELECT v.*,bp.plan_id,p.start_zone,p.end_zone,
 row_number() OVER(PARTITION BY v.b_id,v.run_no,v.role ORDER BY enter_time,visit_id) AS visit_rank,
 count(*) OVER(PARTITION BY v.b_id,v.run_no,v.role) AS visit_count
 FROM mob.zone_visit v JOIN ref.bus_plan bp USING(b_id) JOIN parking p USING(plan_id)
), dwell AS (
 SELECT b_id,run_no,
 sum(extract(epoch FROM dwell)/60) FILTER(WHERE role='get_parking' AND (start_zone IS DISTINCT FROM end_zone OR visit_rank=1)) AS start_min,
 sum(extract(epoch FROM dwell)/60) FILTER(WHERE role='set_parking' AND (start_zone IS DISTINCT FROM end_zone OR (visit_rank=visit_count AND visit_count>1))) AS end_min,
 sum(extract(epoch FROM dwell)/60) FILTER(WHERE role='pickup') AS pickup_min,
 sum(extract(epoch FROM dwell)/60) FILTER(WHERE role='entrance') AS entrance_min,
 sum(extract(epoch FROM dwell)/60) FILTER(WHERE role='dropoff') AS dropoff_min
 FROM visits GROUP BY b_id,run_no
), per_bus AS (
 SELECT bp.plan_id,r.run_no,r.b_id,extract(epoch FROM duration(r.traj))/60 AS observed_min,
 coalesce(d.start_min,0) AS start_min,coalesce(d.end_min,0) AS end_min,
 coalesce(d.pickup_min,0) AS pickup_min,coalesce(d.entrance_min,0) AS entrance_min,coalesce(d.dropoff_min,0) AS dropoff_min
 FROM mob.bus_run r JOIN ref.bus_plan bp USING(b_id) LEFT JOIN dwell d USING(b_id,run_no)
)
SELECT s.plan_id,s.run_no,s.company_name,z.zone_name AS entrance_name,s.avg_kmh,s.avg_km,
 count(*) AS tracked_buses,round(avg(b.observed_min)::numeric,1) AS avg_observed_min,
 round(avg(b.start_min)::numeric,1) AS avg_get_parking_min,
 round(avg(b.pickup_min)::numeric,1) AS avg_pickup_min,
 round(avg(b.entrance_min)::numeric,1) AS avg_entrance_min,
 round(avg(b.dropoff_min)::numeric,1) AS avg_dropoff_min,
 round(avg(b.end_min)::numeric,1) AS avg_set_parking_min
FROM slowest s JOIN per_bus b USING(plan_id,run_no)
LEFT JOIN ref.plan_zone pz ON pz.plan_id=s.plan_id AND pz.role='entrance'
LEFT JOIN ref.zone z USING(zone_id)
GROUP BY s.plan_id,s.run_no,s.company_name,z.zone_name,s.avg_kmh,s.avg_km;
SELECT * FROM dw.slowest_zone_dwell ORDER BY avg_kmh,plan_id,run_no;
