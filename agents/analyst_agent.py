"""Agent 3 · Risk Analyst: chat on ASI:One, explains dilution risk, pushes filing alerts."""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from datetime import date, timedelta

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

from dw import llm

from .chat_common import tickers_from_names
from .marketplace_agents import BEARCASE, text_message
from .messages import FilingAlert, ProfileRequest, ProfileResponse, WatchRequest, WatchResponse

HELP = (
    "I'm a dilution watchdog for small-cap stocks. I read SEC filings so you don't have to.\n\n"
    "Try:\n"
    "• \"How risky is CTOR?\": dilution risk score with the reasons (cash runway, warrants, "
    "convertibles, recent offerings)\n"
    "• \"Watch AUID\": I'll message you when it files for a share sale\n"
    "• \"Stop watching AUID\" · \"What am I watching?\"\n\n"
    "Not investment advice: I summarize public filings and link to them."
)

INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["analyze", "watch", "unwatch", "list", "help"]},
        "tickers": {"type": "array", "items": {"type": "string"},
                    "description": "Stock ticker symbols mentioned, uppercase, without $."},
    },
    "required": ["intent", "tickers"],
    "additionalProperties": False,
}

EXPLAIN_SYSTEM = """You are a dilution risk analyst talking to a retail investor in a chat app. \
You get a JSON profile computed from SEC filings. Explain the dilution risk in plain English.

Format:
- First line: "**TICKER: dilution risk SCORE/100 (LEVEL)**" plus one sentence on the main reason.
- Then 3-5 short bullets with the concrete numbers from the profile: months of cash left, \
warrants and their exercise prices, convertibles (call out ones that convert at a discount to \
market), fully diluted stake shrinkage, recent offerings, shelf registrations.
- If the profile has "market" (live price), add one bullet with the price and, when warrant \
prices are known, how many warrant shares are in the money (exercise price at or below the \
price: the ones most likely to become new shares) versus out of the money.
- Then one line "What to watch:" with the next likely event.
- If the profile has "news", add "In the news:" with the 1-2 headlines most relevant to \
dilution or financing (title, source, date). Skip unrelated headlines.
- End with links to the latest report and the latest offering filing if present, then \
"_Not investment advice._"

Use only numbers in the profile, never invent any. The score comes from SEC filings only; \
never say the price changed it. If the profile has warnings, mention what is missing in one \
short clause. Keep it under 250 words."""

_STOP = {"I", "A", "AN", "AND", "THE", "IS", "IT", "ME", "MY", "OF", "ON", "OR", "TO", "IN",
         "FOR", "HOW", "WHAT", "ARE", "AM", "DO", "BE", "SO", "IF", "AT", "BY", "US", "WE",
         "OK", "HI", "SEC", "ATM", "CEO", "USD", "IPO", "ETF", "FAQ", "AI", "PLEASE", "RISK"}


def _tickers_fallback(text: str, known: dict) -> list[str]:
    """$-prefixed or ALL-CAPS words. Unknown ones are kept so the user hears they weren't found."""
    out = []
    for c in re.findall(r"\$?\b[A-Za-z]{1,5}\b", text):
        t = c.lstrip("$").upper()
        if (c.startswith("$") or (c.isupper() and (t in known or len(t) >= 3))) \
                and t not in _STOP and t not in out:
            out.append(t)
    return out


_MENTION = re.compile(r"@?agent1[a-z0-9]{20,}", re.I)  # ASI:One prefixes "@agent1…" mentions

# Phrases clear enough that the rules decide, whatever the LLM says.
_SURE = [
    ("unwatch", r"\b(unwatch|stop (watching|tracking|alerting)|unsubscribe)\b"),
    ("list", r"\b(what|which)\b.*\b(am i|i'?m|are you)\b.*\b(watch|track|monitor)|"
             r"\b(my|show|list)\b.*\b(watch ?list|watching|alerts|subscriptions)\b|^\s*watch ?list\s*\??$"),
]


def _sure_intent(text: str):
    t = text.lower()
    for intent, rx in _SURE:
        if re.search(rx, t):
            return intent
    return None


def _intent_fallback(text: str) -> str:
    t = text.lower()
    if re.search(r"\b(unwatch|stop watching|remove|unsubscribe)\b", t):
        return "unwatch"
    if re.search(r"\b(watching|watchlist|list)\b", t):
        return "list"
    if re.search(r"\b(watch|alert|monitor|notify|subscribe)\b", t):
        return "watch"
    if re.search(r"\b(help|hello|hi|hey|what can you)\b", t):
        return "help"
    return "analyze"


def _template(p: dict) -> str:
    """Plain explanation without an LLM (used when ASI:One is unavailable)."""
    r = p["risk"]
    lines = [f"**{p['ticker']}: dilution risk {r['score']}/100 ({r['level']})**, {p['company']}"]
    lines += [f"• {x['reason']}" for x in r["reasons"][:6]] or ["• No dilution signals found."]
    if p.get("report"):
        lines.append(f"Latest report: {p['report']['form']} {p['report']['filed']} {p['report']['url']}")
    offers = (p.get("recent_filings") or {}).get("offerings_424b") or []
    if offers:
        lines.append(f"Latest offering: {offers[0]['form']} {offers[0]['filed']} {offers[0]['url']}")
    if p.get("warnings"):
        lines.append("Note: " + " ".join(p["warnings"]))
    lines.append("_Not investment advice._")
    return "\n".join(lines)


def _slim(p: dict) -> dict:
    """Drop bulky fields before sending the profile to the LLM."""
    q = dict(p)
    q.pop("extract_cache", None)  # duplicate of "instruments"
    rf = dict(q.get("recent_filings") or {})
    for k in rf:
        rf[k] = rf[k][:3]
    q["recent_filings"] = rf
    q["news"] = (q.get("news") or [])[:3]
    return q


_INTERIM = re.compile(r"\b(on it|working on|one moment|give me a|thinking|processing|looking into|"
                      r"hang tight|just a (sec|moment))\b", re.I)


def bearcase_question(p: dict) -> str:
    """A fully specified forecast question, so BearCase doesn't need follow-up questions."""
    mk = p.get("market") or {}
    when = (date.today() + timedelta(days=90)).strftime("%B %d, %Y")
    top = (p["risk"]["reasons"] or [{"reason": "dilution signals in SEC filings"}])[0]["reason"]
    ctx = (f"Context from SEC filings: dilution risk {p['risk']['score']}/100; main factor: {top}.")
    if mk.get("price"):
        return (f"Will {p['ticker']} ({p['company']}) stock close below ${mk['price']:g} on {when}? "
                f"Use the {mk.get('exchange') or 'primary exchange'} closing price in USD. {ctx} "
                "Give a probability range and the strongest evidence against your estimate.")
    return (f"Will {p['ticker']} ({p['company']}) stock be lower on {when} than today? {ctx} "
            "Give a probability range and the strongest evidence against your estimate.")


def setup(agent: Agent, cfg: dict, sec, calculator_address: str, watcher_address: str, log):
    proto = Protocol(spec=chat_protocol_spec)
    # All state lives in agent storage, not Python variables: Agentverse-hosted agents reset
    # globals between messages, and storage also survives restarts locally.

    def _get(ctx: Context, key: str) -> dict:
        return ctx.storage.get(key) or {}

    def subs(ctx: Context) -> dict:  # {ticker: [user addresses]}
        return _get(ctx, "subs")

    def set_subs(ctx: Context, d: dict):
        ctx.storage.set("subs", d)

    def push_pending(ctx: Context, key: str, rid: str, user: str):
        d = _get(ctx, key)
        d[rid] = user
        ctx.storage.set(key, d)

    def pop_pending(ctx: Context, key: str, rid: str):
        d = _get(ctx, key)
        user = d.pop(rid, None)
        ctx.storage.set(key, d)
        return user

    async def reply(ctx: Context, to: str, text: str):
        await ctx.send(to, ChatMessage(content=[TextContent(text=text),
                                                EndSessionContent()]))

    bear_min = int(cfg.get("bearcase_min_score", 35))  # ask BearCase for elevated/high risk

    async def ask_bearcase(ctx: Context, user: str, p: dict):
        """Ask BearCase (bought on the marketplace) for a price outlook. Its answer arrives later
        as a chat message from BEARCASE and is forwarded by on_bearcase."""
        pend = [x for x in (ctx.storage.get("bear_pending") or []) if time.time() - x["at"] < 600]
        pend.append({"user": user, "ticker": p["ticker"], "at": time.time()})
        ctx.storage.set("bear_pending", pend)
        await ctx.send(BEARCASE, text_message(bearcase_question(p)))
        log(f"  Asked BearCase about {p['ticker']}")

    async def on_bearcase(ctx: Context, text: str):
        pend = [x for x in (ctx.storage.get("bear_pending") or []) if time.time() - x["at"] < 600]
        if not pend:
            log(f"  BearCase reply with nothing pending: {text[:80]!r}")
            return
        if len(text) < 200 and "%" not in text and _INTERIM.search(text):
            return  # "On it…": keep waiting for the real answer
        # Match the reply to the ticker it mentions, else to the oldest question.
        hit = next((x for x in pend if re.search(rf"\b{re.escape(x['ticker'])}\b", text)), pend[0])
        pend.remove(hit)
        ctx.storage.set("bear_pending", pend)
        if "%" not in text and not re.search(r"probab|likel|chance", text, re.I):
            log(f"  BearCase answered {hit['ticker']} without a forecast; not forwarded: {text[:120]!r}")
            return
        body = text if len(text) <= 1800 else text[:1800].rsplit("\n", 1)[0] + "\n…"
        await reply(ctx, hit["user"], f"📉 **Price outlook for {hit['ticker']}** from BearCase, a "
                    f"marketplace agent by @rb_robbie99:\n\n{body}\n\n_Not investment advice._")
        log(f"  Forwarded BearCase outlook for {hit['ticker']}")

    @proto.on_message(ChatMessage)
    async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
        if sender == BEARCASE:  # an answer from the agent we asked, not a new user request
            await on_bearcase(ctx, msg.text().strip())
            return
        text = _MENTION.sub(" ", msg.text()).strip()
        if not text:
            return
        known = await asyncio.to_thread(sec.ticker_map)

        intent, tickers = None, []
        if llm.api_key():
            try:
                parsed, _ = await asyncio.to_thread(
                    llm.chat, [{"role": "system", "content":
                                "Classify the user's request to a stock dilution bot and extract "
                                "ticker symbols. Intents: 'analyze' = risk assessment of a stock "
                                "(\"how risky is CTOR\"); 'watch' = start alerts (\"watch AUID\"); "
                                "'unwatch' = stop alerts; 'list' = show what they are watching "
                                "(\"what am I watching?\", \"my watchlist\"); 'help' = greetings "
                                "or questions about the bot. Return the US ticker for each stock the "
                                "user named; map company names to tickers (Apple -> AAPL) only if "
                                "you are sure."},
                               {"role": "user", "content": text}],
                    "asi1-mini", INTENT_SCHEMA, "intent", 300, 0.0)
                intent = parsed["intent"]
                tickers = [t.upper().lstrip("$") for t in parsed["tickers"]]
            except Exception as e:
                log(f"  Analyst intent parse failed, using rules: {e}")
        if intent is None:
            intent, tickers = _intent_fallback(text), _tickers_fallback(text, known)
        sure = _sure_intent(text)
        if sure:
            intent = sure
            if sure == "list":
                tickers = []
        elif intent == "analyze" and not tickers and _intent_fallback(text) != "analyze":
            intent = _intent_fallback(text)  # LLM found no ticker to analyze; trust the rules
        # Company names ("apple", "plug power") resolve through SEC's official name list, which
        # beats the LLM's guess and also catches names it missed or turned into fake tickers.
        if intent != "list":
            named = tickers_from_names(text, known)
            caps = _tickers_fallback(text, known)
            if named and (not tickers or any(t not in known for t in tickers)):
                tickers = caps + named
        tickers = [t for t in dict.fromkeys(tickers) if t][:3]

        if intent == "help" or (intent == "analyze" and not tickers):
            await reply(ctx, sender, HELP if intent == "help" else
                        "Which ticker? For example: \"How risky is CTOR?\"\n\n" + HELP)
            return

        if intent in ("watch", "unwatch", "list"):
            s = subs(ctx)
            if intent == "watch":
                for t in tickers:
                    s.setdefault(t, [])
                    if sender not in s[t]:
                        s[t].append(sender)
            elif intent == "unwatch":
                for t in tickers:
                    if sender in s.get(t, []):
                        s[t].remove(sender)
            set_subs(ctx, s)
            push_pending(ctx, "watch_pending", "user", sender)
            action = {"watch": "add", "unwatch": "remove", "list": "list"}[intent]
            # Removing from my alerts doesn't remove it from the shared watchlist; others may watch it.
            if action == "remove":
                mine = sorted(t for t, users in s.items() if sender in users)
                await reply(ctx, sender, f"I'll stop messaging you about {', '.join(tickers)}. "
                            f"You're watching: {', '.join(mine) or 'nothing'}.")
                return
            await ctx.send(watcher_address, WatchRequest(action=action, tickers=tickers))
            return

        for t in tickers:
            if t not in known:
                await reply(ctx, sender, f"I can't find {t} in SEC's ticker list. It may be "
                                         "delisted, OTC without SEC filings, or a typo.")
                continue
            rid = str(uuid.uuid4())
            push_pending(ctx, "pending", rid, sender)
            await ctx.send(calculator_address, ProfileRequest(request_id=rid, ticker=t))

    @proto.on_message(ChatAcknowledgement)
    async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        pass

    @agent.on_message(model=ProfileResponse)
    async def on_profile(ctx: Context, sender: str, msg: ProfileResponse):
        if sender != calculator_address:
            return
        user = pop_pending(ctx, "pending", msg.request_id)
        if not user:
            return
        if msg.error:
            await reply(ctx, user, f"Couldn't analyze {msg.ticker}: {msg.error}")
            return
        p = json.loads(msg.profile_json)
        text = None
        if llm.api_key():
            # The model thinks before it writes and that counts against max_tokens, so a big
            # profile can run out of room. Retry once with more before falling back to the
            # short template. The prompt keeps the answer itself under ~220 words.
            for max_tokens in (5000, 12000):
                try:
                    text, cost = await asyncio.to_thread(
                        llm.chat, [{"role": "system", "content": EXPLAIN_SYSTEM},
                                   {"role": "user", "content": json.dumps(_slim(p), default=str)}],
                        cfg.get("ai", {}).get("model", "asi1"), None, "x", max_tokens, 0.3)
                    break
                except llm.LLMError as e:
                    if "cut off" in str(e) and max_tokens < 12000:
                        log(f"  Analyst explanation for {p['ticker']} cut off; retrying with more room")
                        continue
                    log(f"  Analyst explanation failed, using template: {e}")
                    break
                except Exception as e:
                    log(f"  Analyst explanation failed, using template: {e}")
                    break
        asking = p["risk"]["score"] >= bear_min
        out = text or _template(p)
        if asking:
            out += "\n\n_Asking BearCase, a forecasting agent, for a price outlook. It follows in a minute or two._"
        await reply(ctx, user, out)
        if asking:
            try:
                await ask_bearcase(ctx, user, p)
            except Exception as e:
                log(f"  BearCase request failed: {e}")

    @agent.on_message(model=WatchResponse)
    async def on_watch_resp(ctx: Context, sender: str, msg: WatchResponse):
        if sender != watcher_address:
            return
        user = pop_pending(ctx, "watch_pending", "user")
        if not user:
            return
        mine = sorted(t for t, users in subs(ctx).items() if user in users)
        text = msg.message
        if mine:
            text += f"\n\nYou'll get a message here when any of these file for new shares: {', '.join(mine)}."
        text += f"\nWatchlist being monitored: {', '.join(msg.watchlist) or 'empty'}."
        await reply(ctx, user, text.strip())

    @agent.on_message(model=FilingAlert)
    async def on_alert(ctx: Context, sender: str, msg: FilingAlert):
        if sender != watcher_address:
            return
        users = subs(ctx).get(msg.ticker, [])
        if not users:
            return
        text = (f"🚨 **{msg.ticker} dilution alert** (risk {msg.score}/100)\n"
                f"{msg.company} filed a **{msg.form}** on {msg.filed}.\n{msg.headline}\n"
                + (f"{msg.facts}\n" if msg.facts else "")
                + f"{msg.url}\n\nAsk me \"How risky is {msg.ticker}?\" for the full picture.")
        for u in users:
            await reply(ctx, u, text)

    agent.include(proto, publish_manifest=True)
