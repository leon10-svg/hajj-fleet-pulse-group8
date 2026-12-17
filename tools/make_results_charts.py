#!/usr/bin/env python3
"""Create assignment charts from psql-exported CSVs; never synthesizes measurements."""
import argparse, csv
from pathlib import Path
import matplotlib.pyplot as plt

def read(path):
    with open(path,encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def main():
    p=argparse.ArgumentParser(); p.add_argument('--ingestion',default='results/ingestion_by_minute.csv'); p.add_argument('--plans',default='results/slowest_plans.csv'); p.add_argument('--out',default='docs/charts'); a=p.parse_args(); out=Path(a.out); out.mkdir(parents=True,exist_ok=True)
    if Path(a.ingestion).exists():
      rows=read(a.ingestion)
      if rows:
       x=list(range(len(rows))); actual=[float(r['actual_records']) for r in rows]
       exp_pts=[(i,float(r['expected_records_per_min'])) for i,r in enumerate(rows) if r.get('expected_records_per_min')]
       plt.figure(figsize=(10,4.8)); plt.plot(x,actual,marker='o',label='Observed records/min')
       if exp_pts: plt.plot([p[0] for p in exp_pts],[p[1] for p in exp_pts],marker='s',linestyle='--',label='Expected (status polls)')
       plt.xlabel('Minute index (UTC order)'); plt.ylabel('Records/min'); plt.title('Ingestion volume vs expected rate'); plt.legend(); plt.tight_layout(); plt.savefig(out/'ingestion_rate.png',dpi=180); plt.close()
    if Path(a.plans).exists():
      rows=read(a.plans)
      if rows:
       labels=[r.get('plan_id','')[:8] for r in rows]; vals=[float(r['avg_kmh']) for r in rows]
       plt.figure(figsize=(9,4.8)); plt.bar(labels,vals); plt.xlabel('Plan ID (first 8 characters)'); plt.ylabel('Average speed (km/h)'); plt.title('Five slowest plans'); plt.tight_layout(); plt.savefig(out/'slowest_plans.png',dpi=180); plt.close()
    print('Charts generated only for supplied non-empty CSV files; absent inputs are skipped.')
if __name__=='__main__': main()
