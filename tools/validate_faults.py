#!/usr/bin/env python3
"""Compare a single captured run with its own ground-truth log; never invent matches.
Event-level coverage and row-level precision are separate. Duplicate and delayed
records can share keys; delayed injection is not proof of actual out-of-order delivery.
"""
import argparse, csv, json, os
from collections import Counter, defaultdict
from pathlib import Path

RULES = {'null_field':'missing_field', 'zero_island':'zero_zero_position',
         'gps_jump':'impossible_jump', 'unknown_bus':'unknown_bus', 'late':'late_arrival',
         'out_of_order':'out_of_order', 'duplicate':'duplicate_or_repeated_key',
         'clock_skew':'skewed_clock'}

def match_events(events, rows):
    by_key = defaultdict(list); by_bus = defaultdict(list)
    for row in rows:
        by_key[(row['b_id'],row['dt'])].append(row)
        by_bus[row['b_id']].append(row)
    counts=defaultdict(Counter); details=[]; covered=set(); exact=set(); ambiguous=set()
    for e in events:
        fault=e['fault']; rule=RULES[fault]; c=counts[fault]; c['injected_events']+=1
        bus=e.get('emitted_bId',e.get('bId'))
        candidates=by_bus[bus] if fault=='clock_skew' else by_key[(bus,e.get('dt'))]
        # gps_jump log includes the actual altered coordinates; distinguish duplicates of the same key.
        if fault=='gps_jump':
            candidates=[r for r in candidates if r['lt'] is not None and r['ln'] is not None and abs(r['lt']-e['to_lt'])<1e-6 and abs(r['ln']-e['to_ln'])<1e-6]
        if fault=='null_field':
            candidates=[r for r in candidates if r.get(e['field']) is None]
        if fault=='zero_island':
            candidates=[r for r in candidates if r['lt']==0 and r['ln']==0]
        if fault=='duplicate':
            candidates=sorted(candidates,key=lambda r:r['position_id'])[1:]
        hit=[r for r in candidates if r['reason']==rule]
        covered.update(r['position_id'] for r in candidates)
        exact.update(r['position_id'] for r in hit)
        if len(candidates)>1 and fault!='clock_skew':
            ambiguous.update(r['position_id'] for r in candidates)
        if not candidates: outcome='not_observed'
        elif hit: outcome='matched_rule'
        elif any(r['reason'] for r in candidates): outcome='rejected_other_rule'
        else: outcome='observed_not_rejected'
        c[outcome]+=1
        details.append({'fault':fault,'bus':bus,'dt':e.get('dt'),'wall_ms':e['wall_ms'], 'outcome':outcome,'candidate_rows':len(candidates),'matching_rows':len(hit)})
    rejected={r['position_id'] for r in rows if r['reason']}
    return counts,details,{'captured_rows':len(rows),'rejected_rows':len(rejected), 'same_rule_matched_rows':len(exact),'rejected_with_other_or_ambiguous_truth':len((rejected & covered)-exact),'rejected_without_matching_logged_event':len(rejected-covered),'ambiguous_candidate_rows':len(ambiguous)}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dsn',default=os.getenv('DB_DSN','postgresql://student:student@localhost:5432/transit'))
    ap.add_argument('--fault-log',required=True,type=Path); ap.add_argument('--run',required=True,type=int)
    ap.add_argument('--out',default='results/fault_validation',type=Path); args=ap.parse_args()
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(args.dsn,row_factory=dict_row) as conn:
        polls=conn.execute('SELECT DISTINCT window_start FROM raw.sim_status WHERE runs=%s AND window_start IS NOT NULL',(args.run,)).fetchall()
        if len(polls)!=1: raise SystemExit('Run must have exactly one recorded window_start; use an isolated capture database.')
        start=polls[0]['window_start']
        end=conn.execute('SELECT max(extract(epoch FROM polled_at)*1000)::bigint AS e FROM raw.sim_status WHERE runs=%s',(args.run,)).fetchone()['e']
        # Include missing/clock-skewed device timestamps by arrival window, not inferred dt.
        rows=conn.execute('''SELECT r.position_id,r.b_id,r.dt,r.lt,r.ln,r.sp,d.reason FROM raw.position r LEFT JOIN dq.rejected_position d USING(position_id)
        WHERE extract(epoch FROM coalesce(r.received_at,r.ingested_at))*1000 BETWEEN %s AND %s ORDER BY r.position_id''',(start,end)).fetchall()
    events=[]
    with args.fault_log.open(encoding='utf-8-sig') as f:
        for line in f:
            if not line.strip(): continue
            e=json.loads(line)
            if e.get('fault') in RULES and start<=e['wall_ms']<=end and e.get('run',args.run)==args.run: events.append(e)
    if not events or not rows: raise SystemExit('No overlapping truth events or captured rows: confirm matching simulator, run, and synchronized clocks.')
    counts,details,summary=match_events(events,rows)
    args.out.mkdir(parents=True,exist_ok=True)
    fields=['injected_events','matched_rule','rejected_other_rule','observed_not_rejected','not_observed']
    with (args.out/'by_fault.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=['fault']+fields);w.writeheader()
        for fault,c in sorted(counts.items()): w.writerow({'fault':fault,**{k:c[k] for k in fields}})
    with (args.out/'events.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(details[0]));w.writeheader();w.writerows(details)
    summary.update(run=args.run,window_start_ms=start,window_end_observed_ms=end,truth_log=str(args.fault_log),note='Unmatched rejections are candidates for manual false-positive review, not proven false positives. Not-observed events may never have been emitted. Clock skew is bus-level; other rows can carry multiple faults. Delayed events need not actually be out of order. Dropout and route deviations are excluded.')
    (args.out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2))
if __name__=='__main__': main()
