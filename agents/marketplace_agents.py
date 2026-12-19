"""Agents and skills bought on the hackathon marketplace, and how we call them.

Wiring generated with the Combo Architect MCP (Architech by @fareselattar) and adapted to this
project:

- EarningsIQ by @venkataadityajayarama_: an agent, called over the Fetch.ai Agent Chat Protocol
  with its documented prompt "Analyze TICKER". It returns a plain-English earnings briefing:
  what the latest results say, why they matter and what to watch next. Dilution often follows
  earnings, because a fresh 10-Q makes a shelf registration usable again.
- AlphaScout Live Feeds by @clai74: a skill (no address), integrated as dw/market.py for live
  quotes and news headlines.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from uagents_core.contrib.protocols.chat import ChatMessage, TextContent

EARNINGSIQ = "agent1qd0uv6hhfjalsulxeygpkck8sff5c5krgcqk30ytku0g6mfw77ahu7u2j7w"

BOUGHT = {EARNINGSIQ}


def earnings_question(ticker: str) -> str:
    """EarningsIQ's own prompt format, from its listing ("Analyze AAPL")."""
    return f"Analyze {ticker.upper().strip()}"


def text_message(text: str) -> ChatMessage:
    """A chat message without EndSessionContent, so the seller can reply in the same session."""
    return ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
                       content=[TextContent(type="text", text=text)])
