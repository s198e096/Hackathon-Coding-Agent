"""Agent 2 · Dilution Calculator: cash runway, warrant/convertible overhang, fully diluted stake."""
from __future__ import annotations

import asyncio
import json
import time

from uagents import Agent, Context

from dw.calculator import format_card, profile

from .chat_common import chat_protocol, extract_tickers, reply
from .messages import ProfileRequest, ProfileResponse

CACHE_SECONDS = 1800


def setup(agent: Agent, cfg: dict, sec, analyst_address: str, log):
    model = cfg.get("ai", {}).get("model", "asi1")

    async def get_profile(ctx: Context, t: str) -> dict:
        hit = ctx.storage.get(f"profile:{t}")  # storage, not a dict: hosted agents reset globals
        if hit and time.time() - hit["at"] < CACHE_SECONDS:
            return hit["p"]
        # The AI's reading of the latest 10-Q/10-K is kept until the company files a new one,
        # so everyone asking about the same report gets the same score.
        prior = ctx.storage.get(f"extract:{t}")
        p = await asyncio.to_thread(profile, t, sec, model, True, log, prior)
        if not p.get("error"):
            if p.get("extract_cache") and p["extract_cache"] != prior:
                ctx.storage.set(f"extract:{t}", p["extract_cache"])
            ctx.storage.set(f"profile:{t}", {"at": time.time(), "p": p})
            log(f"  Calculator {t}: risk {p['risk']['score']} (LLM ${p.get('llm_cost_usd', 0):.4f})")
        return p

    @agent.on_message(model=ProfileRequest, replies=ProfileResponse)
    async def on_request(ctx: Context, sender: str, msg: ProfileRequest):
        if analyst_address and sender != analyst_address:
            ctx.logger.warning(f"Ignoring ProfileRequest from unknown sender {sender}")
            return
        t = msg.ticker.upper().strip().lstrip("$")
        try:
            p = await get_profile(ctx, t)
        except Exception as e:
            await ctx.send(sender, ProfileResponse(request_id=msg.request_id, ticker=t,
                                                   error=f"{type(e).__name__}: {e}"))
            return
        await ctx.send(sender, ProfileResponse(request_id=msg.request_id, ticker=t,
                                               profile_json=json.dumps(p), error=p.get("error")))

    # Anyone on ASI:One can also chat with the calculator directly and get the numbers.
    async def on_text(ctx: Context, sender: str, text: str):
        known = await asyncio.to_thread(sec.ticker_map)
        tickers = await extract_tickers(text, known, log)
        if not tickers:
            await reply(ctx, sender, "Send me a ticker (e.g. \"CTOR\" or \"$AUID\") and I'll compute "
                        "its cash runway, warrant and convertible overhang, fully diluted stake "
                        "and a 0-100 dilution risk score from SEC filings.")
            return
        for t in tickers:
            try:
                p = await get_profile(ctx, t)
                await reply(ctx, sender, format_card(p))
            except Exception as e:
                await reply(ctx, sender, f"Couldn't analyze {t}: {e}")

    agent.include(chat_protocol(on_text), publish_manifest=True)
