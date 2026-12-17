-- Raw ingestion layer and staging tables for CSV / REST API reference loads.
SET client_encoding = 'UTF8';

CREATE TABLE IF NOT EXISTS raw.position (
    position_id  bigserial PRIMARY KEY,
    b_id         bigint,
    st           bigint,
    dt           bigint,
    lt           double precision,
    ln           double precision,
    sp           real,
    ang          smallint,
    run_no       integer,
    payload      jsonb NOT NULL,
    ingested_at  timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE raw.position ADD COLUMN IF NOT EXISTS received_at timestamptz;

CREATE TABLE IF NOT EXISTS raw.sim_status (
    status_id     bigserial PRIMARY KEY,
    polled_at     timestamptz NOT NULL DEFAULT now(),
    running       boolean NOT NULL,
    finished      boolean NOT NULL,
    runs          integer NOT NULL,
    window_start  bigint,
    window_end    bigint,
    run_end       bigint,
    speed_factor  double precision,
    active_buses  integer,
    run_buses     integer,
    sim_now       bigint,
    reports_sent  bigint,
    payload       jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.load_audit (
    batch_id     bigserial PRIMARY KEY,
    batch_time   timestamptz NOT NULL DEFAULT now(),
    row_count    integer NOT NULL CHECK (row_count >= 0),
    first_st     bigint,
    last_st      bigint
);

-- Staging tables used by reference loader (COPY / Python UTF-8 load -> normalized 3NF ref.*)
CREATE TABLE IF NOT EXISTS raw.stg_plans (
    plan_id               text,
    owner_company_name    text,
    owner_office_number   text,
    plan_type_name        text,
    period                text,
    transport_type_name   text,
    number_of_buses       text,
    allocated_haj         text,
    timing_start_at       text,
    timing_start_at_hijri text,
    timing_end_at         text,
    timing_end_at_hijri   text,
    get_parking_name      text,
    get_parking_geom      text,
    set_parking_name      text,
    set_parking_geom      text,
    start_point_name      text,
    start_point_geom      text,
    entrance_name         text,
    entrance_point_geom   text,
    entrance_polygon      text,
    end_point_name        text,
    end_geom              text,
    path_geom             text,
    internal_path         text,
    updated_at            text
);

CREATE TABLE IF NOT EXISTS raw.stg_buses (
    service_company  text,
    bus_id           text,
    carrier_code     text,
    carrier_name_en  text,
    plate            text,
    category         text,
    seats            text
);

CREATE TABLE IF NOT EXISTS raw.stg_api_buses (
    bus_id_key           text PRIMARY KEY,
    b_id                 bigint NOT NULL,
    plate                text,
    seats                integer,
    category             text,
    carrier              text,
    company              text,
    plan_id              text,
    owner_office_number  text,
    plan_type            text,
    phase                text,
    transport_type       text,
    trips                integer,
    synthetic            boolean
);
