#!/usr/bin/env python3
"""Run Dilution Watchdog Web: the browser app plus its gateway uAgent, in one process.

  .venv/bin/python run_web.py                 web app at http://127.0.0.1:8080
  .venv/bin/python run_web.py --port 9000

Env (.env): ASI_ONE_API_KEY for warrant/convertible extraction and plain-English summaries.
First run: open the inspector link printed at startup and click Connect -> Mailbox, so EarningsIQ's
replies can reach the gateway agent.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
DATA = ROOT / "data"

try:  # some Python builds lack CA certificates; Agentverse registration then fails
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
except ImportError:
    pass

import uvicorn  # noqa: E402

from run_agents import load_env_file  # noqa: E402
from dw.sec import SECClient  # noqa: E402
from web.gateway import Gateway  # noqa: E402
from web.server import create_app  # noqa: E402


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    with (DATA / "web.log").open("a") as fh:
        fh.write(line + "\n")


def gateway_seed() -> str:
    """The gateway's own identity: different from the three chat agents, so this app can run
    next to them. Keep data/web_seed.json private."""
    p = DATA / "web_seed.json"
    if p.exists():
        return json.loads(p.read_text())["gateway"]
    seed = secrets.token_hex(32)
    p.write_text(json.dumps({"gateway": seed}))
    p.chmod(0o600)
    return seed


async def main_async(args) -> None:
    cfg = json.loads(Path(args.config).read_text())
    sec = SECClient(cfg["sec_user_agent"], DATA)
    gateway = Gateway(gateway_seed(), args.agent_port, log)
    app = create_app(cfg, sec, gateway, DATA, log)

    log(f"Web app:       http://{args.host}:{args.port}")
    log(f"Gateway agent: {gateway.address}")
    log("  Connect its mailbox once (needed for EarningsIQ replies): "
        f"https://agentverse.ai/inspect/?uri=http%3A//127.0.0.1%3A{args.agent_port}"
        f"&address={gateway.address}")

    server = uvicorn.Server(uvicorn.Config(app, host=args.host, port=args.port, log_level="warning"))
    await asyncio.gather(server.serve(), gateway.agent.run_async())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--agent-port", type=int, default=8010)
    args = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    load_env_file(ROOT / ".env")
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
