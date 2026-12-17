-- Historical recovery for this submission; not part of normal ingestion.
-- ONLY execute on a fresh restored COPY named transit_recovered of the original
-- 339659-row capture backup, not on the final recovered database.
-- psql -v ON_ERROR_STOP=1 -d transit_recovered -f sql/recovery/01_reconstruct_local_capture.sql
BEGIN;
DO $$
BEGIN
 IF current_database() <> 'transit_recovered' THEN
    RAISE EXCEPTION 'Use the recovered database clone only';
 END IF;
 IF (SELECT count(*) FROM raw.position) <> 339659 THEN
    RAISE EXCEPTION 'Original capture count does not match; recovery aborted';
 END IF;
END $$;
CREATE SCHEMA recovery;
CREATE TABLE recovery.original_position AS TABLE raw.position;
CREATE TABLE recovery.original_load_audit AS TABLE raw.load_audit;
CREATE TABLE recovery.original_sim_status AS TABLE raw.sim_status;
CREATE TEMP TABLE recovered_positions AS
SELECT * FROM (
 SELECT *, row_number() OVER (PARTITION BY payload ORDER BY received_at, position_id) AS copy_no
 FROM raw.position WHERE st >= 1797467758574
) p WHERE copy_no % 2 = 1;
DO $$ BEGIN
 IF (SELECT count(*) FROM recovered_positions) <> 153684 THEN
    RAISE EXCEPTION 'Unexpected recovered count; recovery aborted';
 END IF;
END $$;
TRUNCATE silver.position, dq.rejected_position, raw.position, raw.load_audit RESTART IDENTITY;
INSERT INTO raw.position
(b_id, st, dt, lt, ln, sp, ang, run_no, payload, ingested_at, received_at)
SELECT b_id, st, dt, lt, ln, sp, ang, run_no, payload, ingested_at, received_at
FROM recovered_positions ORDER BY coalesce(received_at, ingested_at), position_id;
-- Reconstruction of retained transactions; original audit is in recovery schema.
INSERT INTO raw.load_audit(batch_time,row_count,first_st,last_st)
SELECT ingested_at,count(*),min(st),max(st) FROM raw.position GROUP BY ingested_at;
SELECT count(*) AS recovered_records FROM raw.position;
COMMIT;
