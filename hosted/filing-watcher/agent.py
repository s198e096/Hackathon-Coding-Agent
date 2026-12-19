"""Agentverse-hosted Agent 1 · Filing Watcher.

Polls SEC EDGAR for new dilution filings on the watchlist and sends each one to the
Risk Analyst. Agent Secrets: SEC_USER_AGENT, ANALYST_ADDRESS, WATCHLIST (e.g. "CTOR,AUID").
"""
import asyncio
import os
from datetime import datetime

from uagents import Agent, Context

import llm
from ai import Analyzer
from chat_common import chat_protocol, extract_tickers, reply
from messages import FilingAlert, WatchRequest, WatchResponse
from scan import dilution_history, format_history, scan_ticker
from sec import SECClient

agent = Agent()

ANALYST = os.getenv("ANALYST_ADDRESS", "")
POLL_SECONDS = max(5, int(os.getenv("POLL_MINUTES", "15"))) * 60


def _sec():
    ua = os.getenv("SEC_USER_AGENT", "")
    if not ua:
        raise RuntimeError("Set the SEC_USER_AGENT secret, e.g. 'DilutionWatchdog you@email.com'")
    return SECClient(ua)


def _watchlist(ctx: Context) -> list:
    wl = ctx.storage.get("watchlist")
    if wl is None:
        wl = [t.strip().upper() for t in os.getenv("WATCHLIST", "").split(",") if t.strip()]
        ctx.storage.set("watchlist", wl)
    return wl


async def run_check(ctx: Context, only=None):
    sec = _sec()
    analyzer = Analyzer({"model": os.getenv("ASI_MODEL", "asi1")}) if llm.api_key() else None
    seen_all = ctx.storage.get("seen") or {}
    sent = 0
    for t in only or _watchlist(ctx):
        try:
            alerts, seen = await asyncio.to_thread(scan_ticker, sec, t, seen_all.get(t),
                                                   14, 3, 50, analyzer, None, ctx.logger.info)
        except Exception as e:
            ctx.logger.error(f"{t}: scan failed: {e}")
            continue
        seen_all[t] = seen
        ctx.storage.set("seen", seen_all)  # save per ticker, in case a later one fails
        for a in alerts:
            if ANALYST:
                await ctx.send(ANALYST, FilingAlert(**a))
                sent += 1
    ctx.storage.set("last_check", datetime.utcnow().isoformat(timespec="seconds") + "Z")
    ctx.logger.info(f"Checked {len(only or _watchlist(ctx))} tickers, sent {sent} alert(s)")


@agent.on_interval(period=POLL_SECONDS)
async def poll(ctx: Context):
    await run_check(ctx)


@agent.on_message(model=WatchRequest, replies=WatchResponse)
async def on_watch(ctx: Context, sender: str, msg: WatchRequest):
    if ANALYST and sender != ANALYST:
        ctx.logger.warning(f"Ignoring WatchRequest from unknown sender {sender}")
        return
    known = await asyncio.to_thread(_sec().ticker_map)
    wl = _watchlist(ctx)
    tickers = [t.upper().strip().lstrip("$") for t in msg.tickers if t.strip()]
    bad = [t for t in tickers if t not in known]
    ok = [t for t in tickers if t in known]
    text = ""
    if msg.action == "add":
        added = [t for t in ok if t not in wl]
        wl += added
        text = f"Now watching {', '.join(added)}." if added else "Already watching those."
    elif msg.action == "remove":
        removed = [t for t in ok if t in wl]
        wl = [t for t in wl if t not in removed]
        text = f"Stopped watching {', '.join(removed)}." if removed else "Those weren't on the watchlist."
    if bad:
        text += f" Not found on SEC: {', '.join(bad)}."
    ctx.storage.set("watchlist", wl)
    await ctx.send(sender, WatchResponse(watchlist=wl, message=text.strip()))
    if msg.action == "add" and ok:
        await run_check(ctx, only=ok)


CHAT_HELP = ("Send me a ticker (e.g. \"CTOR\") and I'll list its dilution-related SEC filings from "
             "the last 6 months, scored 0-100: shelf registrations, share offerings (424B), "
             "unregistered sales (8-K Item 3.02), ATM programs, reverse-split proxies. "
             "For alerts and a full risk explanation, chat with the Dilution Risk Analyst.")


async def on_text(ctx: Context, sender: str, text: str):
    sec = _sec()
    known = await asyncio.to_thread(sec.ticker_map)
    tickers = await extract_tickers(text, known, ctx.logger.info)
    if not tickers:
        await reply(ctx, sender, CHAT_HELP)
        return
    for t in tickers:
        h = await asyncio.to_thread(dilution_history, sec, t, 180, 40, ctx.logger.info)
        await reply(ctx, sender, format_history(h))


agent.include(chat_protocol(on_text), publish_manifest=True)


if __name__ == "__main__":
    agent.run()
