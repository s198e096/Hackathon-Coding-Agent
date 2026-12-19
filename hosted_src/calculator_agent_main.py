"""Agentverse-hosted Agent 2 · Dilution Calculator.

Cash runway, warrant/convertible overhang and fully diluted ownership from SEC filings.
Agent Secrets: SEC_USER_AGENT, ANALYST_ADDRESS. (ASI:One key is provided by Agentverse.)
"""
import os

from uagents import Agent

import calculator_agent
from sec import SECClient

agent = Agent()

ua = os.getenv("SEC_USER_AGENT", "")
if not ua:
    raise RuntimeError("Set the SEC_USER_AGENT secret, e.g. 'DilutionWatchdog you@email.com'")

calculator_agent.setup(agent, {"ai": {"model": os.getenv("ASI_MODEL", "asi1")}}, SECClient(ua),
                       os.getenv("ANALYST_ADDRESS", ""), print)

if __name__ == "__main__":
    agent.run()
