#!/usr/bin/env python3
"""One-command local smoke/full run, with preflight checks and actual evidence."""
import argparse, os, subprocess, sys, time
from pathlib import Path
import httpx
import psycopg

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
LOCAL_HTTP = "http://localhost:8080"
LOCAL_DB = "postgresql://student:student@localhost:5432/transit"

def run(*parts, **kwargs):
    subprocess.run(parts, check=True, **kwargs)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--full", action="store_true", help="Run all plans (default: first plan only)")
    ap.add_argument("--project", default="hajjfleetfinal", help="Unique Compose project; uses a separate database volume")
    a = ap.parse_args()
    env = os.environ.copy()
    # Explicit local endpoints; never mutate the instructor's shared service.
    env.update(SIM_AUTOSTART="false",SIM_CONFIG_FILE="/config/course.json",
               SIM_HTTP_URL=LOCAL_HTTP,SIM_WS_URL="ws://localhost:8080/ws/positions",
               DB_DSN=LOCAL_DB,API_TOKEN="",ADMIN_TOKEN="")
    run("docker","compose","-p",a.project,"up","-d","--build",env=env)
    for _ in range(120):
        try:
            with psycopg.connect(LOCAL_DB,connect_timeout=2) as conn:
                conn.execute("SELECT 1")
            status=httpx.get(LOCAL_HTTP+"/status",timeout=2).json()
            break
        except (psycopg.Error,httpx.HTTPError,ValueError):
            time.sleep(2)
    else:
        raise SystemExit("Database or simulator was not ready; inspect docker compose logs.")
    if status.get("running"):
        raise SystemExit("A simulator is already running. Stop it yourself or use another isolated stack.")
    # Prevent mixing run counters and reference mappings from unrelated captures.
    with psycopg.connect(LOCAL_DB) as conn:
        if conn.execute("SELECT to_regclass('raw.position')").fetchone()[0] and conn.execute("SELECT EXISTS(SELECT 1 FROM raw.position)").fetchone()[0]:
            raise SystemExit("Existing raw data found. Preserve it and use a NEW Compose project (stop this stack and choose --project NEW_NAME).")
    run(sys.executable,"tools/run_pipeline.py","--prepare-only",env=env)
    results=ROOT/"results";results.mkdir(exist_ok=True)
    # Clear only prior generated result artifacts if the user chose a fresh capture.
    # Refuse rather than silently overwrite unrelated evidence.
    if (results/"capture_counts.csv").exists() or (results/"capture.log").exists():
        raise SystemExit("results/ already contains a capture. Archive or rename it before a new local run.")
    plan = httpx.get(LOCAL_HTTP+"/buses",params={"limit":1},timeout=20).json()["items"][0]["planId"]
    body = {} if a.full else {"filter":{"plan_ids":[plan]}}
    child=subprocess.Popen([sys.executable,"-u","ingest/ingester.py","--wait-new-run"],
                           env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1)
    started=False
    try:
        with (results/"capture.log").open("w",encoding="utf-8") as log:
            for line in child.stdout:
                print(line,end="",flush=True);log.write(line);log.flush()
                if not started and "CAPTURE READY" in line:
                    response=httpx.post(LOCAL_HTTP+"/simulator/start",json=body,timeout=30)
                    response.raise_for_status(); started=True
                    (results/"local_run.json").write_text(response.text,encoding="utf-8")
            if child.wait()!=0 or not started:
                raise SystemExit("Ingester failed or never became ready. Check results/capture.log.")
    finally:
        if child.poll() is None:
            child.terminate()
            try: child.wait(timeout=15)
            except subprocess.TimeoutExpired: child.kill(); child.wait()
    run(sys.executable,"tools/run_pipeline.py","--skip-ingest","--rebuild-derived",env=env)
    import json
    run_no=json.loads((results/"local_run.json").read_text())["runs"]
    truth=ROOT/"logs"/"faults.jsonl"
    if truth.exists():
        run(sys.executable,"tools/validate_faults.py","--fault-log",str(truth),"--run",str(run_no),env=env)
    run(sys.executable,"tools/make_report.py",env=env)
    print("Done. Review docs/report.pdf and results/; local run is not the graded shared run.")
if __name__=="__main__":
    main()
