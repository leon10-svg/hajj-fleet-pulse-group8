# Ten-minute live demonstration
Use the completed run's exports; no need to recapture or benchmark live if it takes too long. Keep results and the report open. Show the code and database for each milestone. Never present a local smoke test as shared-run evidence.

| Time | Show | Explain |
|---|---|---|
| 0:00–0:45 | Report p.1 | Operational question: GPS vs approved transport plans. |
| 0:45–1:30 | Architecture | Streaming raw capture vs SQL batch transformations. |
| 1:30–2:15 | /status and /buses | Device time, server time, API mapping, speed factor, run. |
| 2:15–3:30 | ingester.py, raw.position, raw.load_audit | WebSocket frames → COPY micro-batches, original payload, commit and retry. |
| 3:30–4:30 | ER diagram | Office owns company identity, plan references office, bus-plan and zone bridges. |
| 4:30–5:45 | DQ report, rejected rows | Duplicate, invalid fields, lag, skew, arrival order, implausible speed. |
| 5:45–7:00 | mob.bus_run, mob.zone_visit | Simulated timestamps, metric projection, gap splitting, zone buffer, entry/exit. |
| 7:00–8:10 | bus_speed, slowest_plans and dwell | Distance and time-weighted speed; dwell patterns and caveats. |
| 8:10–9:20 | benchmark_summary.csv and explain_plans.json | Same queries, warm-up + five medians, read/hit blocks, scan types, build/size, insertion costs. |
| 9:20–10:00 | Report p.6 | Real-time scale, partitioning, replay, watermarks, missing records and reflection. |

## Useful SQL in a read-only demo
Connect with `docker compose -p YOUR_PROJECT exec db psql -U student -d transit`.

```sql
SELECT * FROM raw.sim_status ORDER BY status_id DESC LIMIT 2;
SELECT count(*), sum(row_count) FROM raw.load_audit;
SELECT position_id, b_id, dt, payload FROM raw.position LIMIT 5;
SELECT * FROM dq.summary ORDER BY hour_utc,reason;
SELECT b_id,run_no,length(traj) FROM mob.bus_run LIMIT 5;
SELECT * FROM mob.zone_visit LIMIT 5;
SELECT * FROM dw.slowest_zone_dwell ORDER BY avg_kmh;
```
