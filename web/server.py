"""FastAPI web app: dilution risk, live market data and an EarningsIQ briefing in one page.

  GET  /                      the page (web/static/index.html)
  GET  /api/status            gateway address, mailbox hint, whether ASI:One is configured
  GET  /api/quote/{ticker}    AlphaScout live feeds: quote + headlines (fast, no SEC work)
  GET  /api/analyze/{query}   ticker or company name -> dilution profile + plain-English summary
  POST /api/earnings/{ticker} EarningsIQ earnings briefing (waits up to ~2.5 min)

The dilution score comes from SEC filings only (dw/calculator.py). Live price and news come from
the AlphaScout Live Feeds skill (dw/market.py) and are context. EarningsIQ's briefing is shown as
third-party context next to it, never mixed into the score.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from agents.analyst_agent import EXPLAIN_SYSTEM, _slim, _template
from agents.chat_common import tickers_from_names
from dw import llm, market
from dw.calculator import profile

from .gateway import Gateway

STATIC = Path(__file__).resolve().parent / "static"
PROFILE_TTL = 1800  # seconds a computed profile is reused
EARNINGS_TTL = 3600  # earnings change at most once a quarter
_TICKER = re.compile(r"^\$?[A-Za-z][A-Za-z.\-]{0,6}$")


def create_app(cfg: dict, sec, gateway: Gateway, data_dir: Path, log=print) -> FastAPI:
    app = FastAPI(title="Dilution Watchdog Web", docs_url="/api/docs", redoc_url=None)
    model = cfg.get("ai", {}).get("model", "asi1")
    extract_file = data_dir / "web_extract_cache.json"
    extracts: dict = json.loads(extract_file.read_text()) if extract_file.exists() else {}
    profiles: dict[str, tuple[float, dict, str]] = {}  # ticker -> (time, profile, summary)
    briefings: dict[str, tuple[float, dict]] = {}
    locks: dict[str, asyncio.Lock] = {}

    def resolve(query: str) -> str | None:
        """'ctor', '$CTOR' or 'Plug Power' -> ticker in SEC's list."""
        known = sec.ticker_map()
        q = query.strip()
        if _TICKER.match(q) and q.lstrip("$").upper() in known:
            return q.lstrip("$").upper()
        found = tickers_from_names(q, known)
        return found[0] if found else None

    def summarize(p: dict) -> str:
        if not llm.api_key():
            return _template(p)
        try:
            text, cost = llm.chat([{"role": "system", "content": EXPLAIN_SYSTEM},
                                   {"role": "user", "content": json.dumps(_slim(p))}],
                                  model, None, "explanation", 1200, 0.2)
            log(f"  Summary for {p['ticker']} (LLM ${cost:.4f})")
            return str(text).strip()
        except Exception as e:
            log(f"  Summary failed for {p['ticker']}: {e}")
            return _template(p)

    def compute(t: str) -> tuple[dict, str]:
        # The LLM's reading of a 10-Q/10-K is kept until the company files the next one, so the
        # same filing always gives the same score.
        p = profile(t, sec, model, True, log, extracts.get(t))
        if p.get("error"):
            return p, p["error"]
        if p.get("extract_cache") and p["extract_cache"] != extracts.get(t):
            extracts[t] = p["extract_cache"]
            extract_file.write_text(json.dumps(extracts))
        log(f"  {t}: dilution risk {p['risk']['score']} (LLM ${p.get('llm_cost_usd', 0):.4f})")
        return p, summarize(p)

    async def get_profile(t: str) -> tuple[dict, str]:
        hit = profiles.get(t)
        if hit and time.time() - hit[0] < PROFILE_TTL:
            return hit[1], hit[2]
        async with locks.setdefault(t, asyncio.Lock()):  # one computation per ticker at a time
            hit = profiles.get(t)
            if hit and time.time() - hit[0] < PROFILE_TTL:
                return hit[1], hit[2]
            p, summary = await asyncio.to_thread(compute, t)
            if not p.get("error"):
                profiles[t] = (time.time(), p, summary)
            return p, summary

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/status")
    async def status():
        return {
            "gateway_address": gateway.address,
            "inspector_url": (f"https://agentverse.ai/inspect/?uri=http%3A//127.0.0.1%3A{gateway.port}"
                              f"&address={gateway.address}"),
            "llm": bool(llm.api_key()),
            "earningsiq_last_reply": gateway.last_reply_at,
        }

    @app.get("/api/quote/{ticker}")
    async def quote(ticker: str):
        if not _TICKER.match(ticker):
            raise HTTPException(400, "Send a ticker like CTOR.")
        t = ticker.lstrip("$").upper()
        q, news = await asyncio.gather(asyncio.to_thread(market.quote, t),
                                       asyncio.to_thread(market.news, t, "", 5))
        return {"ticker": t, "quote": q, "news": news}

    @app.get("/api/analyze/{query}")
    async def analyze(query: str):
        t = await asyncio.to_thread(resolve, query)
        if not t:
            raise HTTPException(404, f"Couldn't find \"{query}\" in SEC's company list. Try the ticker.")
        p, summary = await get_profile(t)
        if p.get("error"):
            raise HTTPException(404, p["error"])
        slim = _slim(p)
        slim.pop("xbrl_hints", None)
        return {"ticker": t, "profile": slim, "summary": summary}

    @app.post("/api/earnings/{ticker}")
    async def earnings(ticker: str):
        if not _TICKER.match(ticker):
            raise HTTPException(400, "Send a ticker like CTOR.")
        t = ticker.lstrip("$").upper()
        hit = briefings.get(t)
        if hit and time.time() - hit[0] < EARNINGS_TTL:
            return hit[1]
        res = await gateway.ask_earnings(t)
        res["ticker"] = t
        if res["status"] == "answered":
            briefings[t] = (time.time(), res)
        return res

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
