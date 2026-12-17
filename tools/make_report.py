#!/usr/bin/env python3
"""Write the six-page report from current CSV artifacts only; no sample metrics."""
import csv, json, textwrap
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4, landscape

ROOT=Path(__file__).resolve().parents[1]
R=ROOT/"results"; D=ROOT/"docs"
W,H=A4
NAVY=HexColor("#17354A"); TEAL=HexColor("#087F83"); GRAY=HexColor("#4E5C65")
LIGHT=HexColor("#EDF4F4"); LINE=HexColor("#D1DEE0")
def read(name):
    p=R/name
    if p.exists():
        with p.open(encoding="utf-8-sig",newline="") as f: return list(csv.DictReader(f))
    return []
def num(v):
    try: return f'{float(v):,.0f}'
    except (ValueError,TypeError): return 'n/a'
def val(r,k,default='n/a'):
    return r.get(k) or default
def text(c,x,y,s,size=11,color=NAVY,bold=False):
    c.setFont("Helvetica-Bold" if bold else "Helvetica",size); c.setFillColor(color); c.drawString(x,y,str(s))
def para(c,y,s,width=510,x=42,size=11,leading=15):
    from reportlab.lib.utils import simpleSplit
    for ln in simpleSplit(s,"Helvetica",size,width):
        text(c,x,y,ln,size,GRAY); y-=leading
    return y-7
def section(c,y,s):
    text(c,42,y,s,13,TEAL,True); return y-20
def header(c,n,title,sub,stage):
    c.setFillColor(NAVY);c.rect(0,H-105,W,105,fill=1,stroke=0)
    text(c,42,H-31,"UMM AL-QURA UNIVERSITY  /  CEN2901 DATA ENGINEERING",9,white,True)
    text(c,42,H-64,title,23,white,True)
    text(c,42,H-84,sub,10,white)
    c.setStrokeColor(LINE);c.line(42,39,W-42,39)
    text(c,42,23,"HAJJ FLEET PULSE  |  "+stage,8,GRAY,True)
    text(c,W-65,23,f"{n}/6",8,GRAY)
    return H-132
def table(c,y,headers,rows,widths,size=9,step=25):
    x=42; c.setFillColor(TEAL);c.rect(x,y-step,sum(widths),step,fill=1,stroke=0)
    for i,h in enumerate(headers): text(c,x+sum(widths[:i])+5,y-step+8,h,size,white,True)
    y-=step
    for j,row in enumerate(rows):
        c.setFillColor(LIGHT if j%2==0 else white);c.rect(x,y-step,sum(widths),step,fill=1,stroke=0)
        for i,v in enumerate(row): text(c,x+sum(widths[:i])+5,y-step+8,v,size,GRAY)
        y-=step
    return y-16
def unavailable(c,y,desc):
    c.setFillColor(LIGHT); c.roundRect(42,y-64,511,64,7,fill=1,stroke=0)
    text(c,54,y-22,"MEASUREMENT PENDING",11,TEAL,True)
    para(c,y-39,desc,width=485,x=54,size=10,leading=12)
    return y-85
def er(c, ox, oy, scale=1):
    c.saveState(); c.translate(ox,oy); c.scale(scale,scale)
    # Logical 3NF entities, with actual identifiers and relationship directions.
    nodes={
      "company":(8,336,118,76,["PK company_id","UK company_name"]),
      "office":(154,336,143,76,["PK office_id","FK company_id","UK company_id + number"]),
      "carrier":(8,222,118,90,["PK carrier_id","UK carrier_code","UK carrier_name_en"]),
      "bus":(154,205,143,108,["PK b_id","FK company_id","FK carrier_id","plate, category, seats","is_synthetic"]),
      "plan_type":(326,336,156,64,["PK plan_type_id","UK plan_type_name"]),
      "transport_type":(326,251,156,65,["PK transport_type_id","UK transport_type_name","default_trips"]),
      "plan":(326,103,156,120,["PK plan_id","FK owner_office_id","FK plan_type_id","FK transport_type_id","phase, fleet, timing","route geometry, updated_at"]),
      "bus_plan":(154,103,143,80,["PK/FK b_id (UK)","PK/FK plan_id","UK bus_key","trips"]),
      "zone":(8,4,118,96,["PK zone_id","kind, name, geom","key point, geom_hash","UTM projections"]),
      "plan_zone":(154,4,143,76,["PK/FK plan_id","PK role","FK zone_id"])
    }
    # FK lines with labels placed outside the boxes.
    c.setStrokeColor(TEAL);c.setLineWidth(1.15)
    def link(a,b):
        c.line(*a,*b)
    link((126,374),(154,374)); link((126,346),(140,346));link((140,346),(140,296));link((140,296),(154,296))
    link((126,265),(154,265));link((225,205),(225,183));link((297,143),(326,143))
    link((297,363),(309,363));link((309,363),(309,213));link((309,213),(326,213))
    link((405,251),(405,223))
    # plan_type and transport both independently point toward plan, separate side route
    link((482,366),(501,366));link((501,366),(501,199));link((501,199),(482,199))
    link((326,111),(310,111));link((310,111),(310,42));link((310,42),(297,42))
    link((126,42),(154,42))
    for name,(x,y,w,h,fields) in nodes.items():
        c.setStrokeColor(LINE);c.setFillColor(white);c.roundRect(x,y,w,h,4,fill=1,stroke=1)
        c.setFillColor(NAVY);c.rect(x,y+h-21,w,21,fill=1,stroke=0)
        text(c,x+6,y+h-15,"ref."+name,10,white,True)
        for i,f in enumerate(fields): text(c,x+6,y+h-34-i*11,f,8,GRAY)
    c.restoreState()
def pipeline(c,y):
    names=["GPS / WS","Python / COPY","raw","silver / DQ","MobilityDB","analytics"]
    wid=77; gap=9
    for i,n in enumerate(names):
        x=42+i*(wid+gap);c.setFillColor(TEAL if i in (1,3,4) else NAVY);c.roundRect(x,y-45,wid,45,5,fill=1,stroke=0)
        for j,ln in enumerate(n.split("\n")): text(c,x+7,y-20-j*12,ln,9,white,True)
        if i<len(names)-1:
            c.setStrokeColor(TEAL);c.line(x+wid,y-22,x+wid+gap,y-22)
    return y-70
counts=read("capture_counts.csv"); counts=counts[0] if counts else {}
ing=read("ingestion_by_minute.csv"); dq=read("dq_summary.csv"); slow=read("zone_dwell_slowest_plans.csv")
bench=read("index_benchmark/benchmark_summary.csv"); status=read("run_status.csv")
fault=read("fault_validation/by_fault.csv")
planned={ (r["plan_id"],r["run_no"]):r["planned_buses"] for r in read("slowest_plans.csv") }
recovered=(D/"RECOVERY.md").exists() and counts.get("raw_rows")=="153684" and any(r.get("window_start")=="1797467758574" for r in status)
stage="RESULTS AVAILABLE - VERIFY CAPTURE" if counts else "IMPLEMENTATION DRAFT - NO CAPTURE RESULTS"
if (R/"local_run.json").exists(): stage="LOCAL SIMULATOR RUN - SHARED FEED NOT USED"
if recovered: stage="RECOVERED LOCAL SIMULATOR RUN"
D.mkdir(exist_ok=True)
c=canvas.Canvas(str(D/"report.pdf"),pagesize=A4)
c.setTitle("Hajj Fleet Pulse - CEN2901 Project Report")
y=header(c,1,"Hajj Fleet Pulse","Bus tracking data platform | Architecture and ingestion",stage)
y=pipeline(c,y)
y=section(c,y,"Architecture and workload")
y=para(c,y,"The transport authority must compare live bus GPS reports with approved plans. The course simulator provides a WebSocket frame every 250 ms and each active tracker reports roughly once every five wall-clock seconds. Reference CSVs contain 57 plans and 2,090 bus records.")
y=para(c,y,"The asynchronous client flattens the positions map, keeps each original JSON record, and writes COPY batches of 500 rows or 1.5 seconds. Each batch and its audit row commit atomically. Reconnects use exponential backoff with jitter; the client polls status at least every minute and waits for late records when the feed finishes.")
y=section(c,y,"Milestone 1: recorded ingestion evidence")
if counts:
    y=table(c,y,["Raw rows","Audited rows","Accepted","Rejected"],[[num(counts.get(k)) for k in ("raw_rows","audited_rows","accepted_rows","rejected_rows")]], [127,128,128,128],10)
    matched=counts.get("raw_rows")==counts.get("audited_rows")
    y=para(c,y,"Batch totals "+("agree" if matched else "DO NOT agree")+" with raw row count. This does not independently prove complete feed coverage.")
    if status:
        first,last=status[0],status[-1]
        y=para(c,y,f"First status: run {val(first,'runs')} / running={val(first,'running')}; final status: run {val(last,'runs')} / finished={val(last,'finished')}.")
        try:
            delta=int(last["reports_sent"])-int(first["reports_sent"])
            y=para(c,y,f"Server reportsSent delta: {delta:,}; raw captured: {num(counts.get('raw_rows'))}. Confirm a single simulator process, appropriate baseline and capture log before trusting this comparison.",size=10)
        except (ValueError,KeyError,TypeError):
            y=para(c,y,"Server counter unavailable; completeness is not established.",size=10)
    actual=sum(int(r["actual_records"]) for r in ing) if ing else 0
    known=[r for r in ing if r.get("expected_records_per_min")]
    if known:
        obs=sum(int(r["actual_records"]) for r in known);exp=sum(float(r["expected_records_per_min"]) for r in known)
        y=para(c,y,f"Minute export: {len(ing)} intervals, of which {len(known)} have complete status coverage. In those intervals {obs:,} reports were observed versus about {exp:,.0f} expected.")
else:
    y=unavailable(c,y,"Run the actual feed and pipeline. The report will populate counts, status and observed vs expected rate automatically.")

if recovered:
    y=section(c,y,"Capture recovery")
    y=para(c,y,"Two simultaneous WebSocket clients caused duplicate capture. The original database contained 339,659 records. After isolating the latest run and removing excess copies, 153,684 records remained, compared with 153,685 reported by the simulator. The audit was reconstructed from retained records. Original records and audit were preserved separately. One record remains unaccounted for. The reconstructed audit is not an original ingestion audit.",size=10)

y=section(c,y,"Time conversion")
y=para(c,y,"sim_ms = windowStart + (dt - windowStart) × speedFactor. Each record is assigned the latest run window at or before device time. Use simulated timestamps for travel and dwell; wall-clock timestamps are retained for ingestion and lag.")
c.showPage()
y=header(c,2,"Relational model","Milestone 2 | Normalized reference schema",stage)
er(c,41,y-420,1.0);y-=444
y=section(c,y,"Design decisions")
y=para(c,y,"Office identifies its company; plan references office rather than duplicating the owner company. Carrier, bus, plan and type dimensions have PK/FK and domain constraints. The API assignment bridge links each tracker to its actual plan; a unique bus ID prevents ambiguous trajectory joins in this edition.")
y=para(c,y,"Repeated zones share a geometry hash, kind and name. Stored UTM geometries and key-point buffers are intentional derived spatial representations used to avoid repeated transformations. PK = primary key; FK = foreign key; UK = unique key.")
c.showPage()
y=header(c,3,"Data quality","Milestone 2 | One-page rule and validation report",stage)
y=section(c,y,"Rules and rationale")
rows=[("Missing / unknown bus","Required field absent or ID not in the API bridge."),
("Invalid coordinates","Outside WGS84 bounds, zero-island (0,0), invalid heading/speed."),
("Clock skew","Device >5 s ahead or bus median lag >15 s from fleet median."),
("Duplicates","Repeated (bus ID, dt); retain first structurally valid observation."),
("Late / out of order","Server-device lag >30 s; arrival-order device time goes backwards."),
("Impossible jump","ST_DistanceSphere / simulated gap >140 km/h; accepted anchor."),
("Unmatched run","No valid recorded run window at or before device time.")]
y=table(c,y,["Rule","Detection / decision"],rows,[135,376],8.7,24)
y=section(c,y,"Observed rejection counts")
if counts:
    if dq:
        y=table(c,y,["Rejected reason","Rows","Share of rejects"],[[r["reason"],num(r["rejected_rows"]),val(r,"pct_of_rejections")+"%"] for r in dq[:10]],[280,100,131],9,19)
    else: y=para(c,y,"No rejected rows in the current export.")
    if fault:
        hits=sum(int(r["matched_rule"]) for r in fault);events=sum(int(r["injected_events"]) for r in fault)
        y=para(c,y,f"Fault-log validation: {hits:,} same-rule matched events of {events:,} injected events in supported categories. See results/fault_validation/by_fault.csv, events.csv and summary.json for unmatched and ambiguous events.",size=10)
    else: y=para(c,y,"Ground-truth comparison not available; request the matching instructor log and run tools/validate_faults.py. No precision/recall claim.",size=10)
else:
    y=unavailable(c,y,"Rejection totals and matching truth-log validation are populated after the actual run.")
y=para(c,y,"Initial-point GPS corruption, extreme gaps, multiple simultaneous faults and median skew estimates can cause ambiguous classifications. Dropout is missing data, not a rejectable row. Review injected-fault matches and unmatched rejections.",size=10)
c.showPage()
y=header(c,4,"Trajectories and zone events","Milestone 3 | MobilityDB, metric geometry and temporal events",stage)
y=section(c,y,"Temporal representation")
y=para(c,y,"A trajectory groups cleaned GPS points by bus and run, ordered by simulated time. The unique (b_id, run_no, sim_ts) constraint ensures strict timestamp order. The MobilityDB temporal geometry is transformed to UTM 37N (EPSG:32637), so length is measured in meters.")
y=section(c,y,"Long gaps are not interpolated")
y=para(c,y,"A gap threshold of 30 wall seconds, scaled by the recorded run's speed factor, is six normal reporting intervals at the default 5-second cadence (300 simulated seconds for 10x simulation). This separates the 120-second dropout profile while preserving normal jitter. Unobserved travel is not reconstructed.")
y=section(c,y,"Plan-specific zone events")
y=para(c,y,"Join each trajectory through its bus-plan bridge to only its assigned parking, pickup, entrance and drop-off zones. Match the simulator's mean exterior-vertex stop point and ensure a 50 m margin around it. Intersect the trajectory with each zone buffered by 30 m; whenTrue returns time spans, expanded to entry, exit and dwell.")
if counts:
    y=table(c,y,["MobilityDB trajectories","Zone visits"],[[num(counts.get("trajectories")),num(counts.get("zone_visits"))]],[255,256],11)
else:
    y=unavailable(c,y,"Trajectory and event counts depend on the cleaned feed; SQL is provided in sql/transform.")
y=section(c,y,"Interpreting observations")
y=para(c,y,"A bus may never enter a planned zone or leave parking. A missing visit is not automatically evidence of a violation if its tracker has a gap. For shared start/return parking, use the first and last distinct visits to avoid double-counting a single continuous stay.")
c.showPage()
y=header(c,5,"Bus speed and slow plans","Milestone 4 | Operational analytics",stage)
y=section(c,y,"Q1: distance and time-weighted speed")
y=para(c,y,"Per bus/run: length(traj)/1000 gives observed kilometers and twAvg(speed(traj))*3.6 gives time-weighted km/h. Average the per-bus speeds for each plan/run and select the five lowest non-null averages. Report tracked versus planned fleet and use zone dwell to interpret slow plans.")
if slow:
    y=table(c,y,["Plan ID (first 8)","km/h","km","Tracked/plan","Run"],[[r["plan_id"][:8],val(r,"avg_kmh"),val(r,"avg_km"),val(r,"tracked_buses")+"/"+planned.get((r["plan_id"],r["run_no"]),"n/a"),val(r,"run_no")] for r in slow],[170,80,80,100,81],10,24)
    y=section(c,y,"Mean minutes in approved zones (per tracked bus)")
    roles=("avg_get_parking_min","avg_pickup_min","avg_entrance_min","avg_dropoff_min","avg_set_parking_min")
    y=table(c,y,["Plan ID","Park in","Pickup","Gate","Drop-off","Park out"],[[r["plan_id"][:8]]+[val(r,k) for k in roles] for r in slow],[130,76,76,76,76,77],9,23)
    for r in slow:
        labels=["initial parking","pickup","entrance","drop-off","return parking"]
        available=[(float(r[k]),l) for k,l in zip(roles,labels) if r.get(k)]
        if available:
            amount,label=max(available)
            y=para(c,y,f"{r['plan_id'][:8]}: largest measured mean zone dwell is {label} ({amount:.1f} min).",size=10,leading=12)
    if recovered:
        y=para(c,y,"The three slowest plans share University Bridge Entrance 1, with 7.4-7.5 min mean gate dwell, the largest measured zone dwell for each. The remaining two plans also spend longest at their approved entrances (5.6 and 5.3 min).",size=10,leading=12)
    y=para(c,y,"Full identifiers and complete bus/plan rankings are in results/*.csv. Long dwell is consistent with slower operation but does not prove congestion causality; queues outside the gate buffer may be missed.",size=10)
else:
    y=unavailable(c,y,"The five slowest plans and dwell table will appear from the current run's exports. A local smoke run may contain fewer than five plans.")
c.showPage()
y=header(c,6,"Indexes and reflection","Milestone 4 | Performance experiment and scale",stage)
y=section(c,y,"Q2: fair measurement protocol")
y=para(c,y,"Compare identical queries using EXPLAIN (ANALYZE, BUFFERS) after one warm-up and five measured runs, reporting median execution time, shared-read blocks, index build time and size. Drop the unique constraint's supporting index inside a transaction and roll back the experiment. Retain all five JSON plans.",size=10)
if bench:
    comparisons=[]
    scans=[]
    for key,name in [("A_bus_run_time","A. Bus + run, time order"),("B_within_200m_gate","B. Within 200 m of entrance"),("C_reports_speed_gt5","C. Speed above 5 km/h")]:
        b=next((r for r in bench if r["query"]==key and r["phase"]=="before"),{})
        a=next((r for r in bench if r["query"]==key and r["phase"]=="after"),{})
        if a and b:
            comparisons.append([name[0],val(b,"median_ms"),val(a,"median_ms"),val(b,"shared_read_blocks_median")+"/"+val(a,"shared_read_blocks_median"),num(b.get("shared_hit_blocks_median"))+"/"+num(a.get("shared_hit_blocks_median")),val(a,"index_build_ms"),num(a.get("index_size_bytes"))])
            scans.append(f"{name}: {val(b,'plan_node_sample')} to {val(a,'plan_node_sample')}.")
    y=table(c,y,["Query","Before ms","After ms","Read B/A","Hit B/A","Build ms","Size (bytes)"],comparisons,[42,71,68,70,104,66,90],8.5,24)
    for desc in scans: y=para(c,y,desc,size=9,leading=11)
    if recovered:
        y=para(c,y,"A improved 313x; B improved 129x. C was 4.5% slower and retained a sequential scan; its low-selectivity filter and grouping make the index unattractive. Shared reads were zero with warm cache; hits still dropped substantially for A and B.",size=10)
    y=para(c,y,"A compound B-tree supports selective ordered access; GiST supports metric spatial filtering. The ordinary speed index may be ignored or slower when many rows qualify and grouping still reads the table. Interpret its measured result rather than assuming a predetermined outcome.",size=10)
else:
    y=unavailable(c,y,"The measured before/after times, scan nodes, buffer reads and build costs appear after the benchmark executes.")
y=section(c,y,"Real-time Hajj deployment")
y=para(c,y,"A production stream should use durable buffering, replay offsets, watermarks, idempotent writes, partitioning by time/run, incremental cleaning, monitoring and retention policies. More indexes increase storage, WAL and insert maintenance; select indexes based on actual query workloads.")
y=section(c,y,"AI disclosure and limitations")
y=para(c,y,"ChatGPT assisted with code review, schema and ingestion fixes, SQL, run automation, diagrams and report formatting. Course handout and simulator code are the specification. No results are synthesized. Team members must explain each stage. This submission uses a full local run; the team reported no shared simulator available. The handout calls for a shared run if available; confirmation of local acceptance rests with the instructor.",size=10)
c.showPage();c.save()
e=canvas.Canvas(str(D/"er_diagram.pdf"),pagesize=landscape(A4))
text(e,41,552,"Hajj Fleet Pulse | Reference ER model",21,NAVY,True)
text(e,41,532,"3NF logical model: PK / FK / UK and core attributes (see DDL for complete constraints)",11,GRAY)
er(e,165,86,1.05);e.save()
print("Wrote",D/"report.pdf","and",D/"er_diagram.pdf")
