#!/usr/bin/env python3
"""Run the three Dilution Watchdog agents (uAgents Bureau) plus the local dashboard.

  .venv/bin/python run_agents.py            all three agents + dashboard at http://127.0.0.1:8765
  .venv/bin/python run_agents.py --no-email  log filing alerts instead of emailing them

Env: ASI_ONE_API_KEY (ASI:One LLM), DW_SMTP_PASSWORD (optional email alerts).
The Risk Analyst uses an Agentverse mailbox so ASI:One users can chat with it; open the
inspector link printed at startup and click Connect -> Mailbox once.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import secrets
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from uagents import Agent  # noqa: E402

from agents import analyst_agent, calculator_agent, watcher_agent  # noqa: E402
from dw.dashboard import serve  # noqa: E402
from dw.sec import SECClient  # noqa: E402
from dw.store import Store  # noqa: E402

DATA = ROOT / "data"
LOG = DATA / "watcher.log"


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    with LOG.open("a") as fh:
        fh.write(line + "\n")


def load_env_file(path: Path) -> None:
    """Read KEY=value lines from .env (for the background service, which has no terminal).
    Variables already set in the environment win."""
    import os
    if not path.exists():
        return
    if path.stat().st_mode & 0o077:
        print(f"Warning: {path} is readable by other users; run: chmod 600 '{path}'")
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        v = v.strip().strip("'").strip('"')
        os.environ.setdefault(k, v)


def seeds() -> dict:
    """Stable private seeds per agent (they define the agents' addresses). Keep this file secret."""
    p = DATA / "agent_seeds.json"
    if p.exists():
        return json.loads(p.read_text())
    s = {k: secrets.token_hex(32) for k in ("watcher", "calculator", "analyst")}
    p.write_text(json.dumps(s, indent=2))
    p.chmod(0o600)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    ap.add_argument("--no-email", action="store_true")
    ap.add_argument("--no-dashboard", action="store_true")
    args = ap.parse_args()

    DATA.mkdir(exist_ok=True)
    load_env_file(ROOT / ".env")
    cfg = json.loads(Path(args.config).read_text())
    store = Store(DATA / "watcher.db")
    sec = SECClient(cfg["sec_user_agent"], DATA)
    sd = seeds()

    def make(key: str, name: str, port: int, readme: str, description: str) -> Agent:
        # Each agent has its own mailbox + port, so each is registered on Agentverse and
        # findable/chattable on ASI:One. They run in one process, so messages between them
        # are still delivered locally.
        return Agent(name=name, seed=sd[key], port=port, mailbox=True,
                     publish_agent_details=True, readme_path=str(ROOT / "agents" / readme),
                     description=description)

    analyst = make("analyst", "dilution-risk-analyst", int(cfg.get("analyst_port", 8001)),
                   "README_analyst.md",
                   "Dilution watchdog for small-cap stocks: plain-English dilution risk from SEC "
                   "filings (cash runway, warrants, convertibles, offerings) plus filing alerts.")
    watcher = make("watcher", "dilution-filing-watcher", int(cfg.get("watcher_port", 8002)),
                   "README_watcher.md",
                   "Monitors SEC EDGAR for share-dilution filings (S-1/S-3 shelves, 424B offerings, "
                   "8-K Item 3.02, ATM programs, reverse-split proxies) and scores them 0-100.")
    calculator = make("calculator", "dilution-calculator", int(cfg.get("calculator_port", 8003)),
                      "README_calculator.md",
                      "Computes a stock's cash runway, warrant/convertible overhang and fully "
                      "diluted ownership from SEC filings, with a 0-100 dilution risk score.")

    watcher_agent.setup(watcher, cfg, sec, store, analyst.address, not args.no_email, log)
    calculator_agent.setup(calculator, cfg, sec, analyst.address, log)
    analyst_agent.setup(analyst, cfg, sec, calculator.address, watcher.address, log)

    if not args.no_dashboard:
        from dw.checker import check
        port = int(cfg.get("dashboard_port", 8765))
        serve(store, cfg, lambda: check(cfg, sec, store, not args.no_email, log), port)
        log(f"Dashboard: http://127.0.0.1:{port}")

    log("Agents (connect each once in the Agentverse inspector: Connect -> Mailbox):")
    for a, label in ((analyst, "Risk Analyst"), (watcher, "Filing Watcher"),
                     (calculator, "Dilution Calculator")):
        log(f"  {label:<19} {a.address}\n    https://agentverse.ai/inspect/"
            f"?uri=http%3A//127.0.0.1%3A{a._port}&address={a.address}")

    loop = asyncio.get_event_loop()
    try:
        with contextlib.suppress(asyncio.CancelledError, KeyboardInterrupt):
            loop.run_until_complete(asyncio.gather(
                analyst.run_async(), watcher.run_async(), calculator.run_async()))
    finally:
        log("Stopped.")

if __name__ == "__main__":
    main()
