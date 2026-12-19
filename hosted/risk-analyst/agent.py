"""Agentverse-hosted Agent 3 · Risk Analyst (chat with it on ASI:One).

Agent Secrets: SEC_USER_AGENT, CALCULATOR_ADDRESS, WATCHER_ADDRESS.
"""
import os

from uagents import Agent

import analyst_agent
from sec import SECClient

agent = Agent()

ua = os.getenv("SEC_USER_AGENT", "")
if not ua:
    raise RuntimeError("Set the SEC_USER_AGENT secret, e.g. 'DilutionWatchdog you@email.com'")

analyst_agent.setup(agent, {"ai": {"model": os.getenv("ASI_MODEL", "asi1")}}, SECClient(ua),
                    os.getenv("CALCULATOR_ADDRESS", ""), os.getenv("WATCHER_ADDRESS", ""), print)

if __name__ == "__main__":
    agent.run()
