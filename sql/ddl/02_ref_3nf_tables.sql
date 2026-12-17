-- Normalized 3NF reference schema with primary keys, foreign keys, NOT NULL, CHECK, and GiST spatial indexes.
SET client_encoding = 'UTF8';

CREATE TABLE IF NOT EXISTS ref.company (
    company_id    serial PRIMARY KEY,
    company_name  text NOT NULL UNIQUE CHECK (btrim(company_name) <> '')
);

CREATE TABLE IF NOT EXISTS ref.office (
    office_id      serial PRIMARY KEY,
    company_id     integer NOT NULL REFERENCES ref.company(company_id),
    office_number  text NOT NULL CHECK (btrim(office_number) <> ''),
    UNIQUE (company_id, office_number)
);

CREATE TABLE IF NOT EXISTS ref.carrier (
    carrier_id       serial PRIMARY KEY,
    carrier_code     text UNIQUE,
    carrier_name_en  text NOT NULL UNIQUE CHECK (btrim(carrier_name_en) <> '')
);

CREATE TABLE IF NOT EXISTS ref.bus (
    b_id          bigint PRIMARY KEY CHECK (b_id > 0),
    company_id    integer NOT NULL REFERENCES ref.company(company_id),
    carrier_id    integer REFERENCES ref.carrier(carrier_id),
    plate         text NOT NULL CHECK (btrim(plate) <> ''),
    category      text NOT NULL CHECK (btrim(category) <> ''),
    seats         integer NOT NULL CHECK (seats >= 0),
    is_synthetic  boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS ref.plan_type (
    plan_type_id    serial PRIMARY KEY,
    plan_type_name  text NOT NULL UNIQUE CHECK (btrim(plan_type_name) <> '')
);

CREATE TABLE IF NOT EXISTS ref.transport_type (
    transport_type_id    serial PRIMARY KEY,
    transport_type_name  text NOT NULL UNIQUE CHECK (btrim(transport_type_name) <> ''),
    default_trips        integer NOT NULL CHECK (default_trips > 0)
);

-- Deduplicated zones shared across plans (parking, pickup, entrance, dropoff).
-- Each zone contains its key point (with a 50 m margin around the key point so boundary points are included).
CREATE TABLE IF NOT EXISTS ref.zone (
    zone_id        serial PRIMARY KEY,
    zone_kind      text NOT NULL CHECK (zone_kind IN ('parking', 'pickup', 'entrance', 'dropoff')),
    zone_name      text NOT NULL CHECK (btrim(zone_name) <> ''),
    geom           geometry(Geometry, 4326) NOT NULL,
    geom_utm       geometry(Geometry, 32637) NOT NULL,
    key_point      geometry(Point, 4326) NOT NULL,
    key_point_utm  geometry(Point, 32637) NOT NULL,
    geom_hash      text NOT NULL,
    UNIQUE (zone_kind, zone_name, geom_hash)
);

CREATE INDEX IF NOT EXISTS idx_ref_zone_geom_gist ON ref.zone USING gist (geom);
CREATE INDEX IF NOT EXISTS idx_ref_zone_geom_utm_gist ON ref.zone USING gist (geom_utm);

CREATE TABLE IF NOT EXISTS ref.plan (
    plan_id                uuid PRIMARY KEY,
    owner_office_id        integer NOT NULL REFERENCES ref.office(office_id),
    plan_type_id           integer NOT NULL REFERENCES ref.plan_type(plan_type_id),
    transport_type_id      integer NOT NULL REFERENCES ref.transport_type(transport_type_id),
    phase                  text NOT NULL CHECK (btrim(phase) <> ''),
    number_of_buses        integer NOT NULL CHECK (number_of_buses >= 0),
    allocated_haj          integer NOT NULL CHECK (allocated_haj >= 0),
    timing_start_at        time NOT NULL,
    timing_start_at_hijri  smallint NOT NULL CHECK (timing_start_at_hijri BETWEEN 1 AND 30),
    timing_end_at          time NOT NULL,
    timing_end_at_hijri    smallint NOT NULL CHECK (timing_end_at_hijri BETWEEN 1 AND 30),
    path_geom              geometry(LineString, 4326),
    path_geom_utm          geometry(LineString, 32637),
    internal_path          geometry(LineString, 4326),
    internal_path_utm      geometry(LineString, 32637),
    updated_at             timestamp
);

CREATE INDEX IF NOT EXISTS idx_ref_plan_path_utm_gist ON ref.plan USING gist (path_geom_utm);
CREATE INDEX IF NOT EXISTS idx_ref_plan_internal_utm_gist ON ref.plan USING gist (internal_path_utm);

CREATE TABLE IF NOT EXISTS ref.plan_zone (
    plan_id  uuid NOT NULL REFERENCES ref.plan(plan_id) ON DELETE CASCADE,
    role     text NOT NULL CHECK (role IN ('get_parking', 'set_parking', 'pickup', 'entrance', 'dropoff')),
    zone_id  integer NOT NULL REFERENCES ref.zone(zone_id),
    PRIMARY KEY (plan_id, role)
);

CREATE INDEX IF NOT EXISTS idx_ref_plan_zone_zone_id ON ref.plan_zone (zone_id);

CREATE TABLE IF NOT EXISTS ref.bus_plan (
    b_id       bigint NOT NULL REFERENCES ref.bus(b_id),
    plan_id    uuid NOT NULL REFERENCES ref.plan(plan_id) ON DELETE CASCADE,
    bus_key    text NOT NULL UNIQUE CHECK (btrim(bus_key) <> ''),
    trips      integer NOT NULL CHECK (trips > 0),
    PRIMARY KEY (b_id, plan_id),
    UNIQUE (b_id)
);

CREATE INDEX IF NOT EXISTS idx_ref_bus_plan_plan_id ON ref.bus_plan (plan_id);
