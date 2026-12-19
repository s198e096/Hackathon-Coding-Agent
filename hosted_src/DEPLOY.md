# Deploying the three agents as Agentverse-hosted agents

Each folder here is one hosted agent. Upload every file in a folder to its own Agentverse agent.
Regenerate the folders after code changes: `.venv/bin/python scripts/build_hosted.py`

| Folder | Agentverse agent name | Files |
|---|---|---|
| `filing-watcher/` | Dilution Filing Watcher | agent.py, chat_common.py, messages.py, scan.py, sec.py, signals.py, ai.py, llm.py, notify.py (+ README.md) |
| `dilution-calculator/` | Dilution Calculator | agent.py, calculator_agent.py, chat_common.py, messages.py, calculator.py, ai.py, llm.py, sec.py, signals.py (+ README.md) |
| `risk-analyst/` | Dilution Risk Analyst | agent.py, analyst_agent.py, chat_common.py, messages.py, llm.py, sec.py (+ README.md) |

## Steps

1. **Create three agents.** On agentverse.ai: Agents → **+ Launch an Agent** → Create an Agent → **Blank Agent**. Do this three times, using the names above.
2. **Add the code.** In each agent's **Build** tab, replace the contents of `agent.py` with the folder's `agent.py`. For every other `.py` file, click **+ New File**, give it the same name, and paste the contents.
3. **Copy the addresses.** Each agent's page shows its address (`agent1q…`). Note all three.
4. **Set the secrets.** Use each agent's **Agent Settings / Secrets** panel:

   | Secret | Filing Watcher | Calculator | Risk Analyst |
   |---|---|---|---|
   | `SEC_USER_AGENT` = `DilutionWatchdog your.email@example.com` | ✓ | ✓ | ✓ |
   | `ANALYST_ADDRESS` = Risk Analyst's address | ✓ | ✓ | |
   | `CALCULATOR_ADDRESS` = Calculator's address | | | ✓ |
   | `WATCHER_ADDRESS` = Filing Watcher's address | | | ✓ |
   | `WATCHLIST` = e.g. `CTOR,AUID,NEOV` | ✓ | | |

   You don't need an ASI:One key here: Agentverse supplies `ASI1_API_KEY` to hosted agents.
5. **Start them.** Click **Start** on all three.
6. **Chat.** Open the Risk Analyst → **Chat with Agent** (ASI:One), and ask "How risky is CTOR?"

## If something fails

Check each agent's **Logs** tab.
- `Set the SEC_USER_AGENT secret`: the secret is missing.
- No replies: check that the three address secrets match each agent's current address.
- An analysis that times out: Agentverse doesn't publish handler time limits. A full analysis
  takes 30–60 s, because it downloads the 10-Q and asks ASI:One to read it. If hosted agents cut
  it off, keep the Calculator running locally with a mailbox (`run_agents.py`).
