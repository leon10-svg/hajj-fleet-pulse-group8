-- Transform raw staging tables (raw.stg_plans, raw.stg_buses, raw.stg_api_buses) into normalized 3NF ref.* tables.
SET client_encoding = 'UTF8';

BEGIN;

-- 1. Companies
INSERT INTO ref.company (company_name)
SELECT DISTINCT btrim(name)
FROM (
    SELECT owner_company_name AS name FROM raw.stg_plans
    UNION
    SELECT service_company AS name FROM raw.stg_buses
    UNION
    SELECT company AS name FROM raw.stg_api_buses
) s
WHERE NULLIF(btrim(name), '') IS NOT NULL
ON CONFLICT (company_name) DO NOTHING;

-- 2. Offices
INSERT INTO ref.office (company_id, office_number)
SELECT DISTINCT c.company_id, btrim(s.office_no)
FROM (
    SELECT owner_company_name AS comp, owner_office_number AS office_no FROM raw.stg_plans
    UNION
    SELECT company AS comp, owner_office_number AS office_no FROM raw.stg_api_buses
) s
JOIN ref.company c ON c.company_name = btrim(s.comp)
WHERE NULLIF(btrim(s.office_no), '') IS NOT NULL
ON CONFLICT (company_id, office_number) DO NOTHING;

-- 3. Carriers (from buses.csv first so carrier_code is preserved, then any API-only carrier names)
INSERT INTO ref.carrier (carrier_code, carrier_name_en)
SELECT DISTINCT ON (btrim(carrier_name_en))
    NULLIF(btrim(carrier_code), ''),
    btrim(carrier_name_en)
FROM raw.stg_buses
WHERE NULLIF(btrim(carrier_name_en), '') IS NOT NULL
ORDER BY btrim(carrier_name_en), NULLIF(btrim(carrier_code), '') NULLS LAST
ON CONFLICT (carrier_name_en) DO UPDATE
    SET carrier_code = COALESCE(ref.carrier.carrier_code, EXCLUDED.carrier_code);

INSERT INTO ref.carrier (carrier_code, carrier_name_en)
SELECT DISTINCT NULL::text, btrim(carrier)
FROM raw.stg_api_buses
WHERE NULLIF(btrim(carrier), '') IS NOT NULL
ON CONFLICT (carrier_name_en) DO NOTHING;

-- 4. Plan types & Transport types
INSERT INTO ref.plan_type (plan_type_name)
SELECT DISTINCT btrim(name)
FROM (
    SELECT plan_type_name AS name FROM raw.stg_plans
    UNION
    SELECT plan_type AS name FROM raw.stg_api_buses
) s
WHERE NULLIF(btrim(name), '') IS NOT NULL
ON CONFLICT (plan_type_name) DO NOTHING;

INSERT INTO ref.transport_type (transport_type_name, default_trips)
SELECT DISTINCT
    btrim(name),
    CASE btrim(name)
        WHEN 'تقليدي رد' THEN 1
        WHEN 'تقليدي ردين' THEN 2
        WHEN 'ترددي' THEN 3
        WHEN 'قطار' THEN 3
        ELSE 1
    END
FROM (
    SELECT transport_type_name AS name FROM raw.stg_plans
    UNION
    SELECT transport_type AS name FROM raw.stg_api_buses
) s
WHERE NULLIF(btrim(name), '') IS NOT NULL
ON CONFLICT (transport_type_name) DO NOTHING;

-- 5. Buses (merge CSV buses + API buses including any synthetic buses)
INSERT INTO ref.bus (b_id, company_id, carrier_id, plate, category, seats, is_synthetic)
SELECT DISTINCT ON (b.bus_id::bigint)
    b.bus_id::bigint,
    c.company_id,
    cr.carrier_id,
    COALESCE(NULLIF(btrim(b.plate), ''), 'BUS-' || b.bus_id),
    COALESCE(NULLIF(btrim(b.category), ''), 'unknown'),
    GREATEST(COALESCE(NULLIF(btrim(b.seats), '')::integer, 0), 0),
    false
FROM raw.stg_buses b
JOIN ref.company c ON c.company_name = btrim(b.service_company)
LEFT JOIN ref.carrier cr ON cr.carrier_name_en = btrim(b.carrier_name_en)
WHERE NULLIF(btrim(b.bus_id), '') IS NOT NULL
ON CONFLICT (b_id) DO UPDATE SET
    company_id   = EXCLUDED.company_id,
    carrier_id   = COALESCE(EXCLUDED.carrier_id, ref.bus.carrier_id),
    plate        = EXCLUDED.plate,
    category     = EXCLUDED.category,
    seats        = EXCLUDED.seats;

INSERT INTO ref.bus (b_id, company_id, carrier_id, plate, category, seats, is_synthetic)
SELECT DISTINCT ON (a.b_id)
    a.b_id,
    c.company_id,
    cr.carrier_id,
    COALESCE(NULLIF(btrim(a.plate), ''), 'SIM-' || a.b_id),
    COALESCE(NULLIF(btrim(a.category), ''), 'unknown'),
    GREATEST(COALESCE(a.seats, 0), 0),
    COALESCE(a.synthetic, false)
FROM raw.stg_api_buses a
JOIN ref.company c ON c.company_name = btrim(a.company)
LEFT JOIN ref.carrier cr ON cr.carrier_name_en = btrim(a.carrier)
ON CONFLICT (b_id) DO NOTHING;

-- 6. Deduplicate plans by latest updated_at into a temp view
CREATE TEMP TABLE tmp_latest_plans ON COMMIT DROP AS
SELECT DISTINCT ON (plan_id::uuid)
    plan_id::uuid AS plan_id,
    btrim(owner_company_name) AS company_name,
    btrim(owner_office_number) AS office_number,
    btrim(plan_type_name) AS plan_type_name,
    btrim(period) AS phase,
    btrim(transport_type_name) AS transport_type_name,
    number_of_buses::integer AS number_of_buses,
    allocated_haj::integer AS allocated_haj,
    timing_start_at::time AS timing_start_at,
    timing_start_at_hijri::smallint AS timing_start_at_hijri,
    timing_end_at::time AS timing_end_at,
    timing_end_at_hijri::smallint AS timing_end_at_hijri,
    NULLIF(btrim(get_parking_name), '') AS get_parking_name,
    NULLIF(btrim(get_parking_geom), '') AS get_parking_geom,
    NULLIF(btrim(set_parking_name), '') AS set_parking_name,
    NULLIF(btrim(set_parking_geom), '') AS set_parking_geom,
    NULLIF(btrim(start_point_name), '') AS start_point_name,
    NULLIF(btrim(start_point_geom), '') AS start_point_geom,
    NULLIF(btrim(entrance_name), '') AS entrance_name,
    NULLIF(btrim(entrance_point_geom), '') AS entrance_point_geom,
    NULLIF(btrim(entrance_polygon), '') AS entrance_polygon,
    NULLIF(btrim(end_point_name), '') AS end_point_name,
    NULLIF(btrim(end_geom), '') AS end_geom,
    NULLIF(btrim(path_geom), '') AS path_geom,
    NULLIF(btrim(internal_path), '') AS internal_path,
    NULLIF(btrim(updated_at), '')::timestamp AS updated_at
FROM raw.stg_plans
ORDER BY plan_id::uuid, NULLIF(btrim(updated_at), '')::timestamp DESC NULLS LAST;

-- Match the simulator's vertex_mean for Polygon and MultiPolygon stops.
CREATE OR REPLACE FUNCTION ref.stop_point(g geometry)
RETURNS geometry LANGUAGE SQL IMMUTABLE STRICT PARALLEL SAFE AS $$
 SELECT CASE WHEN GeometryType(g)='POINT' THEN g ELSE (
   SELECT ST_SetSRID(ST_MakePoint(avg(ST_X(pt.geom)), avg(ST_Y(pt.geom))),4326)
   FROM ST_Dump(g) AS poly
   CROSS JOIN LATERAL ST_DumpPoints(ST_ExteriorRing(poly.geom)) AS pt
   WHERE pt.path[1] < ST_NPoints(ST_ExteriorRing(poly.geom))
 ) END
$$;
-- 7. Build deduplicated zones (each zone contains its key point with a 50 m margin in UTM 37N)
CREATE TEMP TABLE tmp_plan_zone_raw ON COMMIT DROP AS
WITH raw_zones AS (
    -- get_parking
    SELECT
        plan_id,
        'get_parking'::text AS role,
        'parking'::text AS zone_kind,
        COALESCE(get_parking_name, 'parking') AS zone_name,
        ST_MakeValid(ST_GeomFromText(get_parking_geom, 4326)) AS base_geom,
        ref.stop_point(ST_GeomFromText(get_parking_geom, 4326)) AS key_pt
    FROM tmp_latest_plans
    WHERE get_parking_geom IS NOT NULL

    UNION ALL

    -- set_parking
    SELECT
        plan_id,
        'set_parking'::text AS role,
        'parking'::text AS zone_kind,
        COALESCE(set_parking_name, 'parking') AS zone_name,
        ST_MakeValid(ST_GeomFromText(set_parking_geom, 4326)) AS base_geom,
        ref.stop_point(ST_GeomFromText(set_parking_geom, 4326)) AS key_pt
    FROM tmp_latest_plans
    WHERE set_parking_geom IS NOT NULL

    UNION ALL

    -- pickup (POINT only in plans.csv -> buffered 50 m around key point)
    SELECT
        plan_id,
        'pickup'::text AS role,
        'pickup'::text AS zone_kind,
        COALESCE(start_point_name, 'pickup') AS zone_name,
        ST_GeomFromText(start_point_geom, 4326) AS base_geom,
        ST_GeomFromText(start_point_geom, 4326) AS key_pt
    FROM tmp_latest_plans
    WHERE start_point_geom IS NOT NULL

    UNION ALL

    -- entrance
    SELECT
        plan_id,
        'entrance'::text AS role,
        'entrance'::text AS zone_kind,
        COALESCE(entrance_name, 'entrance') AS zone_name,
        ST_MakeValid(ST_GeomFromText(COALESCE(entrance_polygon, entrance_point_geom), 4326)) AS base_geom,
        COALESCE(
            ST_GeomFromText(entrance_point_geom, 4326),
            ref.stop_point(ST_GeomFromText(entrance_polygon, 4326))
        ) AS key_pt
    FROM tmp_latest_plans
    WHERE entrance_polygon IS NOT NULL OR entrance_point_geom IS NOT NULL

    UNION ALL

    -- dropoff
    SELECT
        plan_id,
        'dropoff'::text AS role,
        'dropoff'::text AS zone_kind,
        COALESCE(end_point_name, 'dropoff') AS zone_name,
        ST_MakeValid(ST_GeomFromText(end_geom, 4326)) AS base_geom,
        ref.stop_point(ST_GeomFromText(end_geom, 4326)) AS key_pt
    FROM tmp_latest_plans
    WHERE end_geom IS NOT NULL
),
built AS (
    SELECT
        plan_id,
        role,
        zone_kind,
        zone_name,
        ST_PointOnSurface(ST_Transform(key_pt, 32637)) AS key_point_utm_tmp,
        CASE
            WHEN GeometryType(base_geom) = 'POINT'
                THEN ST_Buffer(ST_Transform(key_pt, 32637), 50.0)
            ELSE ST_Union(
                ST_Transform(base_geom, 32637),
                ST_Buffer(ST_Transform(key_pt, 32637), 50.0)
            )
        END AS geom_utm,
        ST_Transform(key_pt, 32637) AS key_point_utm,
        key_pt AS key_point
    FROM raw_zones
)
SELECT
    plan_id,
    role,
    zone_kind,
    zone_name,
    ST_Transform(geom_utm, 4326) AS geom,
    geom_utm,
    key_point,
    key_point_utm,
    md5(ST_AsEWKB(ST_Normalize(geom_utm))) AS geom_hash
FROM built;

INSERT INTO ref.zone (zone_kind, zone_name, geom, geom_utm, key_point, key_point_utm, geom_hash)
SELECT DISTINCT ON (zone_kind, zone_name, geom_hash)
    zone_kind, zone_name, geom, geom_utm, key_point, key_point_utm, geom_hash
FROM tmp_plan_zone_raw
ON CONFLICT (zone_kind, zone_name, geom_hash) DO NOTHING;

-- 8. Plans
INSERT INTO ref.plan (
    plan_id, owner_office_id, plan_type_id, transport_type_id,
    phase, number_of_buses, allocated_haj,
    timing_start_at, timing_start_at_hijri, timing_end_at, timing_end_at_hijri,
    path_geom, path_geom_utm, internal_path, internal_path_utm, updated_at
)
SELECT
    p.plan_id,
    o.office_id,
    pt.plan_type_id,
    tt.transport_type_id,
    p.phase,
    p.number_of_buses,
    p.allocated_haj,
    p.timing_start_at,
    p.timing_start_at_hijri,
    p.timing_end_at,
    p.timing_end_at_hijri,
    ST_GeomFromText(p.path_geom, 4326),
    ST_Transform(ST_GeomFromText(p.path_geom, 4326), 32637),
    ST_GeomFromText(p.internal_path, 4326),
    ST_Transform(ST_GeomFromText(p.internal_path, 4326), 32637),
    p.updated_at
FROM tmp_latest_plans p
JOIN ref.company c ON c.company_name = p.company_name
JOIN ref.office o ON o.company_id = c.company_id AND o.office_number = p.office_number
JOIN ref.plan_type pt ON pt.plan_type_name = p.plan_type_name
JOIN ref.transport_type tt ON tt.transport_type_name = p.transport_type_name
ON CONFLICT (plan_id) DO UPDATE SET
    owner_office_id       = EXCLUDED.owner_office_id,
    plan_type_id          = EXCLUDED.plan_type_id,
    transport_type_id     = EXCLUDED.transport_type_id,
    phase                 = EXCLUDED.phase,
    number_of_buses       = EXCLUDED.number_of_buses,
    allocated_haj         = EXCLUDED.allocated_haj,
    timing_start_at       = EXCLUDED.timing_start_at,
    timing_start_at_hijri = EXCLUDED.timing_start_at_hijri,
    timing_end_at         = EXCLUDED.timing_end_at,
    timing_end_at_hijri   = EXCLUDED.timing_end_at_hijri,
    path_geom             = EXCLUDED.path_geom,
    path_geom_utm         = EXCLUDED.path_geom_utm,
    internal_path         = EXCLUDED.internal_path,
    internal_path_utm     = EXCLUDED.internal_path_utm,
    updated_at            = EXCLUDED.updated_at;

-- 9. Plan-to-zone bridge
INSERT INTO ref.plan_zone (plan_id, role, zone_id)
SELECT
    t.plan_id,
    t.role,
    z.zone_id
FROM tmp_plan_zone_raw t
JOIN ref.zone z
  ON z.zone_kind = t.zone_kind
 AND z.zone_name = t.zone_name
 AND z.geom_hash = t.geom_hash
ON CONFLICT (plan_id, role) DO UPDATE SET zone_id = EXCLUDED.zone_id;

-- 10. Bus-to-plan bridge
INSERT INTO ref.bus_plan (b_id, plan_id, bus_key, trips)
SELECT
    a.b_id,
    a.plan_id::uuid,
    a.bus_id_key,
    GREATEST(COALESCE(a.trips, 1), 1)
FROM raw.stg_api_buses a
JOIN ref.bus b ON b.b_id = a.b_id
JOIN ref.plan p ON p.plan_id = a.plan_id::uuid
ON CONFLICT (b_id, plan_id) DO UPDATE SET
    bus_key   = EXCLUDED.bus_key,
    trips     = EXCLUDED.trips;

DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM raw.stg_api_buses a LEFT JOIN ref.bus_plan bp
            ON a.b_id=bp.b_id AND a.plan_id::uuid=bp.plan_id WHERE bp.b_id IS NULL)
 THEN RAISE EXCEPTION 'API bus missing a reference plan assignment'; END IF;
END $$;
COMMIT;
