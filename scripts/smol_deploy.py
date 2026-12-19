#!/usr/bin/env python3
"""Run the three Dilution Watchdog agents 24/7 on smol cloud (smolmachines.com).

  .venv/bin/python scripts/smol_deploy.py deploy    create the cloud machine, upload, start agents
  .venv/bin/python scripts/smol_deploy.py update    upload current code and restart the agents
  .venv/bin/python scripts/smol_deploy.py status    machine + agent process state
  .venv/bin/python scripts/smol_deploy.py logs      recent agent log output
  .venv/bin/python scripts/smol_deploy.py restart   restart the agents (same code)
  .venv/bin/python scripts/smol_deploy.py stop      stop the agents and the machine (disk kept, stops billing compute)
  .venv/bin/python scripts/smol_deploy.py delete    delete the machine and its disk

Needs: SMOL_CLOUD_TOKEN (smolmachines.com/console/keys) and `uv pip install smolmachines`.
Secrets (ASI_ONE_API_KEY, DW_SMTP_PASSWORD) come from your environment or .env, and are written
to a private .env file inside the machine. The agents' seeds (data/agent_seeds.json) are uploaded
too, so the cloud agents keep the SAME addresses and Agentverse mailboxes as your local ones.
Don't run run_agents.py locally at the same time.
"""
from __future__ import annotations

import io
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path

try:
    from smol import ConnectOptions, Machine, MachineConfig, ResourceSpec
except ImportError:
    sys.exit("Install the smol SDK first:  ~/.local/bin/uv pip install --python .venv/bin/python smolmachines")

ROOT = Path(__file__).resolve().parent.parent
APP = "/workspace/app"
LABELS = {"app": "dilution-watchdog"}
IMAGE = "python:3.12-slim"
CONN = ConnectOptions(target="cloud")

# Inclusions: code, config and the agents' identities. Exclusions: local state and junk.
INCLUDE = ["run_agents.py", "watcher.py", "requirements.txt", "config.json", "agents", "dw",
           "data/agent_seeds.json"]
SKIP_PARTS = {"__pycache__", ".DS_Store"}

# Restart the agents if they ever exit; output goes to the job log and data/service.log.
RUN_LOOP = (f"cd {APP} && while true; do "
            "python -u run_agents.py --no-dashboard 2>&1 | tee -a data/service.log; "
            "echo '[supervisor] agents exited; restarting in 15s' | tee -a data/service.log; "
            "sleep 15; done")


def env_secrets() -> dict:
    vals = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                vals[k.strip().removeprefix("export ").strip()] = v.strip().strip("'\"")
    for k in ("ASI_ONE_API_KEY", "DW_SMTP_PASSWORD"):
        if os.environ.get(k):
            vals[k] = os.environ[k]
    return {k: v for k, v in vals.items() if k in ("ASI_ONE_API_KEY", "DW_SMTP_PASSWORD") and v}


def bundle() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for item in INCLUDE:
            p = ROOT / item
            if not p.exists():
                sys.exit(f"Missing {p}. (data/agent_seeds.json is created by running run_agents.py once.)")
            for f in ([p] if p.is_file() else sorted(p.rglob("*"))):
                if f.is_file() and not SKIP_PARTS & set(f.parts):
                    tar.add(f, arcname=str(f.relative_to(ROOT)))
    return buf.getvalue()


def find() -> Machine | None:
    for s in Machine.list(CONN, labels=LABELS):
        return Machine.connect(s.id, CONN)
    return None


def sh(m: Machine, cmd: str, timeout: float = 600) -> str:
    from smol import ExecOptions
    r = m.exec(["sh", "-c", cmd], ExecOptions(timeout=timeout))
    if r.exit_code != 0:
        sys.exit(f"Command failed ({r.exit_code}): {cmd}\n{r.stdout}\n{r.stderr}")
    return r.stdout


def running_jobs(m: Machine):
    return [j for j in m.jobs() if j.state == "running"]


def stop_jobs(m: Machine):
    for j in running_jobs(m):
        m.job(j.id).cancel()


def upload_and_start(m: Machine):
    secrets = env_secrets()
    if "ASI_ONE_API_KEY" not in secrets:
        print("Note: ASI_ONE_API_KEY not found in env or .env; agents will run rules-only.")
    print("Uploading code and agent identities…")
    m.write_file("/workspace/app.tgz", bundle())
    sh(m, f"mkdir -p {APP}/data && tar xzf /workspace/app.tgz -C {APP} && rm /workspace/app.tgz")
    m.write_file(f"{APP}/.env", "".join(f"{k}={v}\n" for k, v in secrets.items()), mode=0o600)
    print("Installing Python packages (first time takes ~1 min)…")
    sh(m, f"cd {APP} && pip install -q --disable-pip-version-check -r requirements.txt", timeout=900)
    stop_jobs(m)
    job = m.start_job(RUN_LOOP)
    print(f"Agents started (job {job.info().id}). Give them ~20s, then: scripts/smol_deploy.py logs")


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("deploy", "update", "status", "logs", "restart", "stop", "delete", "diag"):
        sys.exit(__doc__)
    if not os.environ.get("SMOL_CLOUD_TOKEN"):
        sys.exit("Set SMOL_CLOUD_TOKEN first (create a key at https://smolmachines.com/console/keys).")
    cmd = sys.argv[1]
    m = find()

    if cmd in ("deploy", "update", "restart"):
        local = subprocess.run(["pgrep", "-f", "run_agents.py"], capture_output=True, text=True).stdout.strip()
        if local:
            sys.exit("run_agents.py is running on this Mac. Stop it first (Ctrl+C, or "
                     "scripts/uninstall_service.sh): the same agents can't run in two places.")

    if cmd == "deploy":
        if m:
            print(f"Machine {m.id} already exists; updating it instead.")
        else:
            print(f"Creating cloud machine ({IMAGE}, 1 vCPU, 1 GB, never auto-stops)…")
            m = Machine.create(MachineConfig(
                name="dilution-watchdog", image=IMAGE, labels=LABELS, network=True,
                auto_stop_seconds=0, resources=ResourceSpec(cpus=1, memory_mb=1024, network=True),
                ready_timeout_seconds=300), CONN)
            print(f"Created machine {m.id}")
        upload_and_start(m)
        return

    if not m:
        sys.exit("No dilution-watchdog machine found. Run: scripts/smol_deploy.py deploy")

    if cmd == "update":
        upload_and_start(m)
    elif cmd == "restart":
        if m.info().get("state") != "started":
            print("Starting machine…")
            m.start()
        stop_jobs(m)
        job = m.start_job(RUN_LOOP)
        print(f"Restarted (job {job.info().id}).")
    elif cmd == "status":
        info = m.info()
        print(f"Machine {m.id}: state={info.get('state')} ready={info.get('ready')}")
        jobs = running_jobs(m)
        print(f"Agent process: {'running (job ' + jobs[0].id + ')' if jobs else 'NOT running: run restart'}")
    elif cmd == "logs":
        print(sh(m, f"tail -n 60 {APP}/data/service.log 2>/dev/null || echo 'no log yet'"))
    elif cmd == "diag":
        # Ask SEC (and the other services the agents use) from inside the machine.
        probe = r'''
import json, urllib.request, urllib.error
ua = json.load(open("config.json"))["sec_user_agent"]
print("User-Agent:", ua)
try:
    print("Public IP:", urllib.request.urlopen("https://api.ipify.org", timeout=10).read().decode())
except Exception as e:
    print("Public IP: unknown", e)
for url in ["https://www.sec.gov/files/company_tickers.json",
            "https://data.sec.gov/submissions/CIK0000320193.json",
            "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent",
            "https://api.asi1.ai/v1/models", "https://agentverse.ai"]:
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print(r.status, url)
    except urllib.error.HTTPError as e:
        body = e.read(600).decode(errors="ignore").replace("\n", " ")
        print(e.code, url, "->", " ".join(body.split())[:300])
    except Exception as e:
        print("ERR", url, e)
'''
        m.write_file(f"{APP}/diag.py", probe)
        print(sh(m, f"cd {APP} && python diag.py"))
    elif cmd == "stop":
        stop_jobs(m)
        m.stop()
        print("Stopped. Disk is kept (small storage charge). Start again with: scripts/smol_deploy.py restart")
    elif cmd == "delete":
        if input(f"Delete machine {m.id} and its disk? Type 'delete': ").strip() == "delete":
            m.delete()
            print("Deleted.")


if __name__ == "__main__":
    main()
