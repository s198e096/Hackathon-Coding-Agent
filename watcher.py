#!/usr/bin/env python3
"""Dilution Watcher: email alerts when a watchlist stock files for a share offering.

  python3 watcher.py run          poll forever + dashboard at http://127.0.0.1:8765
  python3 watcher.py check        one pass, then exit (good for cron/launchd)
  python3 watcher.py serve        dashboard only
  python3 watcher.py test-email   send a sample alert to check SMTP settings

Add --no-email to any command to log alerts instead of sending them.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path

if sys.version_info < (3, 8):
    sys.exit("Python 3.8+ required")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from dw.checker import check  # noqa: E402
from dw.dashboard import serve  # noqa: E402
from dw.notify import build_digest, send_email  # noqa: E402
from dw.sec import SECClient  # noqa: E402
from dw.store import Store  # noqa: E402

LOG = ROOT / "data" / "watcher.log"


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as fh:
        fh.write(line + "\n")


def load_config(path: Path) -> dict:
    if not path.exists():
        sys.exit(f"No config at {path}. Copy config.example.json to config.json and edit it.")
    cfg = json.loads(path.read_text())
    if not cfg.get("watchlist"):
        sys.exit("config.json: 'watchlist' is empty.")
    return cfg


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("command", choices=["run", "check", "serve", "test-email"])
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    ap.add_argument("--no-email", action="store_true", help="log alerts instead of emailing")
    ap.add_argument("--no-browser", action="store_true", help="don't open the dashboard")
    args = ap.parse_args()

    cfg = load_config(Path(args.config))
    store = Store(ROOT / "data" / "watcher.db")
    send = not args.no_email

    if args.command == "test-email":
        subject, text, body = build_digest(
            [{"ticker": "TEST", "score": 85, "form": "424B5", "filed": "2026-01-01",
              "reasons": ["Prospectus supplement: shares being sold off a shelf",
                          "Registered direct offering"],
              "url": "https://www.sec.gov/edgar/search/"}], [])
        send_email(cfg, "[Dilution Watch] test alert", text, body)
        print("Test email sent to", ", ".join(cfg["email"]["to"]))
        return

    sec = SECClient(cfg.get("sec_user_agent", ""), ROOT / "data")
    run_check = lambda: check(cfg, sec, store, send=send, log=log)  # noqa: E731

    if args.command == "check":
        run_check()
        return

    port = int(cfg.get("dashboard_port", 8765))
    serve(store, cfg, run_check, port)
    url = f"http://127.0.0.1:{port}"
    log(f"Dashboard: {url}")
    if not args.no_browser:
        webbrowser.open(url)

    try:
        if args.command == "serve":
            while True:
                time.sleep(3600)
        interval = max(5, int(cfg.get("poll_minutes", 15))) * 60
        while True:
            try:
                run_check()
            except Exception as e:
                log(f"Check failed: {e}")
            time.sleep(interval)
    except KeyboardInterrupt:
        log("Stopped.")


if __name__ == "__main__":
    main()
