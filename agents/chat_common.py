"""Chat-protocol helpers shared by the three agents (each one is chattable on ASI:One)."""
from __future__ import annotations

import asyncio
import re

from uagents import Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

from dw import llm

_STOP = {"I", "A", "AN", "AND", "THE", "IS", "IT", "ME", "MY", "OF", "ON", "OR", "TO", "IN",
         "FOR", "HOW", "WHAT", "ARE", "AM", "DO", "BE", "SO", "IF", "AT", "BY", "US", "WE",
         "OK", "HI", "SEC", "ATM", "CEO", "USD", "IPO", "ETF", "FAQ", "AI", "PLEASE", "RISK"}

TICKER_SCHEMA = {
    "type": "object",
    "properties": {"tickers": {"type": "array", "items": {"type": "string"},
                               "description": "Stock ticker symbols mentioned, uppercase, without $."}},
    "required": ["tickers"],
    "additionalProperties": False,
}


def tickers_fallback(text: str, known: dict) -> list[str]:
    """$-prefixed or ALL-CAPS words. Unknown ones are kept so the user hears they weren't found."""
    out = []
    for c in re.findall(r"\$?\b[A-Za-z]{1,5}\b", text):
        t = c.lstrip("$").upper()
        if (c.startswith("$") or (c.isupper() and (t in known or len(t) >= 3))) \
                and t not in _STOP and t not in out:
            out.append(t)
    return out


_SUFFIX = re.compile(r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|llc|lp|"
                     r"holdings?|group|n\.?v|s\.?a|ag|se|class [a-c]|the)\b\.?", re.I)
# Words a user types around a company name; never treat these alone as a company.
_CHAT_WORDS = {"how", "risky", "risk", "is", "what", "has", "have", "filed", "filing", "filings",
               "watch", "watching", "unwatch", "stop", "alert", "alerts", "list", "my", "me",
               "show", "help", "hello", "stock", "stocks", "share", "shares", "about", "tell",
               "dilution", "diluting", "analyze", "check", "the", "a", "an", "and", "of", "for",
               "on", "in", "to", "is", "it", "are", "am", "i", "you", "please", "any", "new",
               "company", "today", "doing", "going", "will", "does", "do", "can",
               # everyday words that are also company names ("news" -> News Corp)
               "news", "latest", "update", "updates", "info", "price", "prices", "market",
               "markets", "offering", "offerings", "money", "cash", "warrant", "warrants",
               "report", "reports", "trade", "trading", "buy", "sell", "good", "best", "bad",
               "safe", "next", "week", "month", "year", "time", "should", "would", "could",
               "think", "know", "want", "need", "look", "find", "give", "more", "with", "this",
               "that", "them", "they", "there", "here", "just", "like", "your", "about", "thanks",
               "thank", "okay", "yes", "sure", "data", "fund", "funds", "growth", "value",
               "home", "life", "first", "best", "live", "real", "open", "free", "true"}
_name_index: dict = {"src": None, "idx": {}}


def _norm(name: str) -> str:
    name = name.lower().replace("&", " and ").replace(".com", " ")
    name = _SUFFIX.sub(" ", re.sub(r"[^a-z0-9& ]+", " ", name))
    return " ".join(name.split())


def _names(known: dict) -> dict:
    """{normalized company name: ticker}, built once per ticker list. SEC lists the biggest
    companies first, so the first ticker for a name (the main share class) wins."""
    if _name_index["src"] is not known:
        idx, first, firsts = {}, {}, {}
        for t, (_cik, title) in known.items():
            n = _norm(title)
            if len(n) >= 3 and n not in _CHAT_WORDS:
                idx.setdefault(n, t)
            w = n.split()[0] if n else ""
            if len(w) >= 4 and w not in _CHAT_WORDS:
                first.setdefault(w, t)
                firsts.setdefault(w, set()).add(n)
        # "rivian" -> Rivian Automotive, "ford" -> Ford Motor: a first word that starts at most two
        # company names (e.g. a company and its trust) identifies it. Common first words like
        # "american" or "first" start dozens and are skipped.
        for w, t in first.items():
            if len(firsts[w]) <= 2:
                idx.setdefault(w, t)
        _name_index.update(src=known, idx=idx)
    return _name_index["idx"]


def tickers_from_names(text: str, known: dict) -> list[str]:
    """Company names in the message ("apple", "Plug Power", "sound hound") mapped to tickers.
    Longest match wins, so "plug power" beats a company called "Plug"."""
    idx = _names(known)
    words = _norm(text).split()
    out, i = [], 0
    while i < len(words):
        for n in range(min(5, len(words) - i), 0, -1):
            phrase = " ".join(words[i:i + n])
            if n == 1 and (phrase in _CHAT_WORDS or len(phrase) < 3):
                continue
            t = idx.get(phrase) or (idx.get(phrase.replace(" ", "")) if n > 1 else None)
            if t:
                if t not in out:
                    out.append(t)
                i += n
                break
        else:
            i += 1
    return out


async def extract_tickers(text: str, known: dict, log=print) -> list[str]:
    """Tickers in a chat message: rules first (free), then company names from SEC's list,
    then ASI:One for anything else."""
    found = tickers_fallback(text, known) or tickers_from_names(text, known)
    if not found and llm.api_key():
        try:
            parsed, _ = await asyncio.to_thread(
                llm.chat, [{"role": "system", "content": "Extract stock ticker symbols from the "
                            "message. Map company names to their US ticker if you are sure."},
                           {"role": "user", "content": text}],
                "asi1-mini", TICKER_SCHEMA, "tickers", 200, 0.0)
            found = [t.upper().lstrip("$") for t in parsed["tickers"]]
        except Exception as e:
            log(f"  ticker extraction failed: {e}")
    return list(dict.fromkeys(t for t in found if t))[:3]


async def reply(ctx: Context, to: str, text: str):
    await ctx.send(to, ChatMessage(content=[TextContent(text=text), EndSessionContent()]))


def chat_protocol(handle_text) -> Protocol:
    """A chat protocol that acknowledges each message, then calls handle_text(ctx, sender, text)."""
    proto = Protocol(spec=chat_protocol_spec)

    @proto.on_message(ChatMessage)
    async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
        text = msg.text().strip()
        if text:
            await handle_text(ctx, sender, text)

    @proto.on_message(ChatAcknowledgement)
    async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        pass

    return proto
