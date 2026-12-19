"""Web gateway uAgent: the web app's way to reach EarningsIQ over the Agent Chat Protocol.

EarningsIQ (by @venkataadityajayarama_, bought on the hackathon marketplace) is an agent, so the
web server cannot call it with plain HTTP. This agent runs in the same asyncio loop as the web
server. A web request calls `await gateway.ask_earnings(ticker)`; the agent sends EarningsIQ's
documented prompt ("Analyze TICKER") from its own address, collects the reply (skipping "On it…"
interim messages) and hands it back to the waiting request.

The agent needs a connected Agentverse mailbox so the replies can reach it: run the app once,
open the inspector link it prints, click Connect -> Mailbox.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import ChatAcknowledgement, ChatMessage, chat_protocol_spec

from agents.marketplace_agents import EARNINGSIQ, earnings_question, text_message

# "On it", "one moment"… a seller may send these before the real answer.
_INTERIM = re.compile(r"\b(on it|reading|working on|one moment|give me a|thinking|processing|"
                      r"looking into|hang tight|just a (sec|moment)|fetching|analy[sz]ing)\b", re.I)


@dataclass
class _Job:
    ticker: str
    question: str
    future: asyncio.Future
    sent_at: float = 0.0
    replies: list[str] = field(default_factory=list)


class Gateway:
    def __init__(self, seed: str, port: int, log=print):
        self.log = log
        self.agent = Agent(name="dilution-web-gateway", seed=seed, port=port, mailbox=True,
                           description="Web gateway for Dilution Watchdog: asks EarningsIQ for "
                                       "earnings briefings for the browser app.")
        self._outbox: asyncio.Queue[_Job] = asyncio.Queue()
        self._waiting: list[_Job] = []  # sent to EarningsIQ, no final answer yet (oldest first)
        self.last_reply_at: float | None = None
        self._setup()

    @property
    def address(self) -> str:
        return self.agent.address

    @property
    def port(self) -> int:
        return self.agent._port

    def _setup(self):
        proto = Protocol(spec=chat_protocol_spec)

        @self.agent.on_interval(period=1.0)
        async def flush(ctx: Context):
            # Web requests can't send from the agent directly (they have no Context), so they
            # queue the question and this sends it from the agent's address.
            while not self._outbox.empty():
                job = self._outbox.get_nowait()
                if job.future.done():  # the browser gave up already
                    continue
                job.sent_at = time.time()
                self._waiting.append(job)
                await ctx.send(EARNINGSIQ, text_message(job.question))
                self.log(f"  Asked EarningsIQ about {job.ticker}")

        @proto.on_message(ChatMessage)
        async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
            await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
            if sender != EARNINGSIQ:
                ctx.logger.info(f"Ignoring chat from {sender[:20]}…: this agent only serves the web app")
                return
            self.last_reply_at = time.time()
            self._on_reply(msg.text().strip())

        @proto.on_message(ChatAcknowledgement)
        async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
            pass

        self.agent.include(proto, publish_manifest=True)

    def _on_reply(self, text: str):
        self._waiting = [j for j in self._waiting if not j.future.done()]
        if not self._waiting:
            self.log(f"  EarningsIQ reply with nothing pending: {text[:80]!r}")
            return
        # Match the reply to the ticker it mentions, else to the oldest question.
        job = next((j for j in self._waiting if re.search(rf"\b{re.escape(j.ticker)}\b", text)),
                   self._waiting[0])
        if len(text) < 200 and _INTERIM.search(text):
            job.replies.append(text)  # "On it…": keep waiting for the real answer
            return
        self._waiting.remove(job)
        job.future.set_result(text)

    async def ask_earnings(self, ticker: str, timeout: float = 150) -> dict:
        """Ask EarningsIQ and wait. Returns {status: answered|timeout, text, seconds, question}."""
        question = earnings_question(ticker)
        job = _Job(ticker, question, asyncio.get_running_loop().create_future())
        await self._outbox.put(job)
        start = time.time()
        try:
            text = await asyncio.wait_for(asyncio.shield(job.future), timeout)
            status = "answered"
        except asyncio.TimeoutError:
            job.future.cancel()
            text, status = " ".join(job.replies), "timeout"
        return {"status": status, "text": text, "seconds": round(time.time() - start),
                "question": question}
