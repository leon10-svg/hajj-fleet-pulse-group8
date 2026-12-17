#!/usr/bin/env python3
"""Run the assignment's three index benchmarks against PostgreSQL/PostGIS.

Requires a populated project database. Writes raw JSON plans and a CSV summary.
The script intentionally does not fabricate results when the database is empty.
"""
from __future__ import annotations
import argparse, csv, json, os, statistics, time
from pathlib import Path
import psycopg

QUERIES = {
    "A_bus_run_time": """SELECT position_id, b_id, run_no, sim_ts, lt, ln, sp, ang FROM silver.position WHERE b_id=%s AND run_no=%s ORDER BY sim_ts""",
    "B_within_200m_gate": """SELECT DISTINCT p.b_id FROM silver.position p JOIN ref.zone z ON z.zone_id=%s WHERE ST_DWithin(ST_Transform(p.geom,32637),z.key_point_utm,200.0)""",
    "C_reports_speed_gt5": """SELECT b_id,COUNT(*) AS moving_reports FROM silver.position WHERE sp>5.0 GROUP BY b_id""",
}
QUERIES["D_partial_speed_comparison"] = QUERIES["C_reports_speed_gt5"]
INDEXES = {
    "A_bus_run_time": ("idx_bench_bus_run_ts", "CREATE INDEX idx_bench_bus_run_ts ON silver.position (b_id,run_no,sim_ts)"),
    "B_within_200m_gate": ("idx_bench_geom_utm_gist", "CREATE INDEX idx_bench_geom_utm_gist ON silver.position USING gist (ST_Transform(geom,32637))"),
    "C_reports_speed_gt5": ("idx_bench_speed", "CREATE INDEX idx_bench_speed ON silver.position (sp)"),
    "D_partial_speed_comparison": ("idx_bench_sp_gt5", "CREATE INDEX idx_bench_sp_gt5 ON silver.position (b_id) WHERE sp>5.0"),
}

def scan_nodes(plan):
    names = []
    if "Scan" in plan.get("Node Type", ""):
        names.append(plan["Node Type"])
    for child in plan.get("Plans", []):
        names.extend(scan_nodes(child))
    return sorted(set(names))

def explain(cur, sql, params):
    cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+sql, params)
    doc=cur.fetchone()[0][0]
    plan=doc["Plan"]
    return doc, float(doc["Execution Time"]), int(plan.get("Shared Read Blocks",0)), int(plan.get("Shared Hit Blocks",0)), " + ".join(scan_nodes(plan)) or plan.get("Node Type","unknown")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--dsn',default=os.getenv('DATABASE_URL','postgresql://student:student@localhost:5432/transit'))
    ap.add_argument('--out',default='results/index_benchmark')
    ap.add_argument('--runs',type=int,default=5)
    args=ap.parse_args();
    if args.runs != 5: ap.error('The course requires exactly five measured runs.')
    out=Path(args.out); out.mkdir(parents=True,exist_ok=True)
    rows=[]; plans={}
    with psycopg.connect(args.dsn) as conn:
      conn.autocommit=False
      with conn.cursor() as cur:
        cur.execute('SELECT COUNT(*) FROM silver.position'); n=cur.fetchone()[0]
        if n==0: raise SystemExit('silver.position is empty; load and transform the feed before benchmarking.')
        cur.execute('SELECT b_id,run_no FROM silver.position GROUP BY b_id,run_no ORDER BY COUNT(*) DESC,b_id LIMIT 1'); bus,run=cur.fetchone()
        cur.execute("SELECT pz.zone_id FROM ref.bus_plan bp JOIN ref.plan_zone pz USING(plan_id) WHERE bp.b_id=%s AND pz.role='entrance' ORDER BY pz.zone_id LIMIT 1",(bus,)); got=cur.fetchone()
        if not got: raise SystemExit('No entrance zone found in ref.zone.')
        gate=got[0]
        params={'A_bus_run_time':(bus,run),'B_within_200m_gate':(gate,), 'C_reports_speed_gt5':(), 'D_partial_speed_comparison':()}
        # Remove prior benchmark artifacts and the unique index that would bias query A.
        cur.execute('DROP INDEX IF EXISTS silver.idx_bench_bus_run_ts')
        cur.execute('DROP INDEX IF EXISTS silver.idx_bench_geom_utm_gist')
        cur.execute('DROP INDEX IF EXISTS silver.idx_bench_sp_gt5')
        cur.execute('DROP INDEX IF EXISTS silver.idx_bench_speed')
        cur.execute('ALTER TABLE silver.position DROP CONSTRAINT IF EXISTS uq_silver_position_bus_run_ts')
        cur.execute("SELECT indexname FROM pg_indexes WHERE schemaname='silver' AND tablename='position' AND indexname <> 'position_pkey'")
        remaining=cur.fetchall()
        if remaining: raise RuntimeError(f'Unexpected existing indexes; inspect before benchmarking: {remaining}')
        for key,sql in QUERIES.items():
          samples=[]; pdocs=[]
          explain(cur,sql,params[key]) # one warm-up
          for _ in range(args.runs):
            doc,ms,read,hit,node=explain(cur,sql,params[key]); samples.append((ms,read,hit,node)); pdocs.append(doc)
          med=statistics.median(x[0] for x in samples)
          rows.append({'query':key,'phase':'before','median_ms':round(med,3),'shared_read_blocks_median':statistics.median(x[1] for x in samples),'shared_hit_blocks_median':statistics.median(x[2] for x in samples),'plan_node_sample':samples[-1][3],'index_name':'','index_build_ms':'','index_size_bytes':''})
          plans[key+'_before']=pdocs
          idxname,ddl=INDEXES[key]
          t0=time.perf_counter(); cur.execute(ddl); build=(time.perf_counter()-t0)*1000
          cur.execute('ANALYZE silver.position')
          samples=[]; pdocs=[]
          explain(cur,sql,params[key])
          for _ in range(args.runs):
            doc,ms,read,hit,node=explain(cur,sql,params[key]); samples.append((ms,read,hit,node)); pdocs.append(doc)
          cur.execute('SELECT pg_relation_size(%s::regclass)',('silver.'+idxname,)); size=cur.fetchone()[0]
          rows.append({'query':key,'phase':'after','median_ms':round(statistics.median(x[0] for x in samples),3),'shared_read_blocks_median':statistics.median(x[1] for x in samples),'shared_hit_blocks_median':statistics.median(x[2] for x in samples),'plan_node_sample':samples[-1][3],'index_name':idxname,'index_build_ms':round(build,3),'index_size_bytes':size})
          plans[key+'_after']=pdocs
          cur.execute('DROP INDEX silver.'+idxname)
        conn.rollback() # restore dropped constraint/index state and remove benchmark indexes
    with (out/'benchmark_summary.csv').open('w',newline='',encoding='utf-8') as f:
      w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (out/'parameters.json').write_text(json.dumps({'bus_id':bus,'run_no':run,'entrance_zone_id':gate,'silver_rows':n,'runs':5},indent=2),encoding='utf-8')
    (out/'explain_plans.json').write_text(json.dumps(plans,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Benchmark complete: {n:,} silver rows. Results: {out.resolve()}')
if __name__=='__main__': main()
