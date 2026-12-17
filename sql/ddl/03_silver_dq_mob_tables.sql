-- Cleaned silver layer, data-quality quarantine, and MobilityDB trajectory / zone-event tables.
SET client_encoding = 'UTF8';

CREATE TABLE IF NOT EXISTS silver.position (
    position_id  bigint PRIMARY KEY REFERENCES raw.position(position_id),
    b_id         bigint NOT NULL REFERENCES ref.bus(b_id),
    run_no       integer NOT NULL CHECK (run_no > 0),
    st           bigint NOT NULL,
    dt           bigint NOT NULL,
    sim_ts       timestamptz NOT NULL,
    lt           double precision NOT NULL CHECK (lt BETWEEN -90 AND 90),
    ln           double precision NOT NULL CHECK (ln BETWEEN -180 AND 180),
    sp           real NOT NULL CHECK (sp >= 0),
    ang          smallint NOT NULL CHECK (ang BETWEEN 0 AND 359),
    geom         geometry(Point, 4326) NOT NULL,
    CONSTRAINT uq_silver_position_bus_run_ts UNIQUE (b_id, run_no, sim_ts)
);

CREATE TABLE IF NOT EXISTS dq.rejected_position (
    position_id  bigint PRIMARY KEY REFERENCES raw.position(position_id),
    reason       text NOT NULL CHECK (reason IN (
        'missing_field',
        'unknown_bus',
        'coordinate_out_of_range',
        'zero_zero_position',
        'skewed_clock',
        'no_matching_run',
        'duplicate_or_repeated_key',
        'late_arrival',
        'out_of_order',
        'impossible_jump'
    )),
    detail       jsonb,
    rejected_at  timestamptz NOT NULL DEFAULT now()
);

CREATE OR REPLACE VIEW dq.summary AS
SELECT
    date_trunc('hour', r.ingested_at) AS hour_utc,
    d.reason,
    COUNT(*)::bigint AS rejected_count
FROM dq.rejected_position d
JOIN raw.position r ON r.position_id = d.position_id
GROUP BY 1, 2
ORDER BY 1, 3 DESC, 2;

CREATE TABLE IF NOT EXISTS mob.bus_run (
    b_id     bigint NOT NULL REFERENCES ref.bus(b_id),
    run_no   integer NOT NULL CHECK (run_no > 0),
    traj     tgeompoint NOT NULL,
    PRIMARY KEY (b_id, run_no)
);

CREATE INDEX IF NOT EXISTS idx_mob_bus_run_traj_gist ON mob.bus_run USING gist (traj);

CREATE TABLE IF NOT EXISTS mob.zone_visit (
    visit_id    bigserial PRIMARY KEY,
    b_id        bigint NOT NULL,
    run_no      integer NOT NULL,
    zone_id     integer NOT NULL REFERENCES ref.zone(zone_id),
    role        text NOT NULL CHECK (role IN ('get_parking', 'set_parking', 'pickup', 'entrance', 'dropoff')),
    enter_time  timestamptz NOT NULL,
    exit_time   timestamptz NOT NULL,
    dwell       interval NOT NULL,
    FOREIGN KEY (b_id, run_no) REFERENCES mob.bus_run(b_id, run_no) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_mob_zone_visit_bus_run ON mob.zone_visit (b_id, run_no);
CREATE INDEX IF NOT EXISTS idx_mob_zone_visit_zone ON mob.zone_visit (zone_id, role);
