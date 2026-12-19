"""Agents and skills bought on the hackathon marketplace, and how we call them.

Wiring generated with the Combo Architect MCP (Architech by @fareselattar) and adapted to this
project:

- BearCase by @rb_robbie99: an agent, called over the Fetch.ai Agent Chat Protocol. The Risk
  Analyst asks it for a price outlook on elevated- and high-risk tickers and forwards its answer.
- AlphaScout Live Feeds by @clai74: a skill (no address), integrated as dw/market.py for live
  quotes and news headlines.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from uagents_core.contrib.protocols.chat import ChatMessage, TextContent

BEARCASE = "agent1qwzak9pq3dt9xqds3stkhxf0rjh7758jt9yrx95wr6lfgvezrnyf2vxel6f"

BOUGHT = {BEARCASE}


def text_message(text: str) -> ChatMessage:
    """A chat message without EndSessionContent, so the seller can reply in the same session."""
    return ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
                       content=[TextContent(type="text", text=text)])
