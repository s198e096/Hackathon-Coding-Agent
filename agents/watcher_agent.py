"""Agent 1 · Filing Watcher: polls SEC EDGAR for new dilution filings on the watchlist."""
from __future__ import annotations

import asyncio
import json

from uagents import Agent, Context

from dw.checker import check
from dw.notify import ai_facts
from dw.scan import dilution_history, format_history

from .chat_common import chat_protocol, extract_tickers, reply
from .messages import FilingAlert, WatchRequest, WatchResponse

CHAT_HELP = ("Send me a ticker (e.g. \"CTOR\") and I'll list its dilution-related SEC filings from "
             "the last 6 months, scored 0-100: shelf registrations, share offerings (424B), "
             "unregistered sales (8-K Item 3.02), ATM programs, reverse-split proxies. "
             "For alerts and a full risk explanation, chat with the Dilution Risk Analyst.")


def setup(agent: Agent, cfg: dict, sec, store, analyst_address: str, send_email: bool, log):
    # The watchlist lives in the database so chat changes survive restarts. config.json seeds it.
    saved = store.get_meta("watchlist")
    if saved:
        cfg["watchlist"] = json.loads(saved)  # dashboard reads the same list object
    else:
        store.set_meta("watchlist", json.dumps(cfg["watchlist"]))

    async def run_check(ctx: Context):
        result = await asyncio.to_thread(check, cfg, sec, store, send_email, log)
        if result.get("skipped"):
            return
        for row in result.get("alert_rows", []):
            key = f"forwarded:{row['accession']}"
            if store.get_meta(key):
                continue
            ai = row.get("ai")
            await ctx.send(analyst_address, FilingAlert(
                ticker=row["ticker"], company=row.get("company") or "", form=row["form"],
                filed=row["filed"], url=row["url"], score=row["eff_score"],
                headline=ai["headline"] if ai else "; ".join(row["reasons"]),
                facts=ai_facts(ai) if ai else ""))
            store.set_meta(key, "1")

    @agent.on_interval(period=max(5, int(cfg.get("poll_minutes", 15))) * 60)
    async def poll(ctx: Context):
        await run_check(ctx)

    @agent.on_message(model=WatchRequest, replies=WatchResponse)
    async def on_watch(ctx: Context, sender: str, msg: WatchRequest):
        if sender != analyst_address:
            ctx.logger.warning(f"Ignoring WatchRequest from unknown sender {sender}")
            return
        known = await asyncio.to_thread(sec.ticker_map)
        wl = list(cfg["watchlist"])
        tickers = [t.upper().strip().lstrip("$") for t in msg.tickers if t.strip()]
        bad = [t for t in tickers if t not in known]
        ok = [t for t in tickers if t in known]
        if msg.action == "add":
            added = [t for t in ok if t not in wl]
            wl += added
            text = (f"Now watching {', '.join(added)}." if added else "Already watching those.")
        elif msg.action == "remove":
            removed = [t for t in ok if t in wl]
            wl = [t for t in wl if t not in removed]
            text = (f"Stopped watching {', '.join(removed)}." if removed else "Those weren't on the watchlist.")
        else:
            text = ""
        if bad:
            text += f" Not found on SEC: {', '.join(bad)}."
        cfg["watchlist"][:] = wl
        store.set_meta("watchlist", json.dumps(wl))
        await ctx.send(sender, WatchResponse(watchlist=wl, message=text.strip()))
        if msg.action == "add" and ok:
            asyncio.create_task(run_check(ctx))  # backfill the new tickers right away

    # Anyone on ASI:One can chat with the watcher directly to look up a ticker's filings.
    async def on_text(ctx: Context, sender: str, text: str):
        known = await asyncio.to_thread(sec.ticker_map)
        tickers = await extract_tickers(text, known, log)
        if not tickers:
            await reply(ctx, sender, CHAT_HELP)
            return
        for t in tickers:
            h = await asyncio.to_thread(dilution_history, sec, t, 180, 40, log)
            await reply(ctx, sender, format_history(h))

    agent.include(chat_protocol(on_text), publish_manifest=True)
