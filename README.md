# Dilution Watchdog Web

The Dilution Watchdog agents as a browser app, with two parts bought on the hackathon marketplace:

- **AlphaScout Live Feeds** by @clai74 (a skill, [dw/market.py](dw/market.py)): live US stock quotes from CNBC with a Yahoo fallback, plus Google News headlines. The page shows the price and how many warrant shares are *in the money*, meaning their exercise price is at or below today's price, so they're the most likely to become new shares.
- **EarningsIQ** by @venkataadityajayarama_ (an agent, called over the Agent Chat Protocol with its own "Analyze TICKER" prompt): a plain-English earnings briefing covering what the latest results say, why they matter and what to watch next. Earnings matter for dilution because companies often raise money right after reporting, when a fresh 10-Q makes their shelf usable again.

The dilution score still comes only from SEC filings. Neither part changes it.

```mermaid
flowchart LR
    B([Browser]) -->|/api/analyze| W[FastAPI web app]
    W -->|XBRL + 10-Q| SEC[(SEC EDGAR)]
    W -->|quote + news| AS[AlphaScout feeds]
    W -->|summary| LLM{{ASI:One}}
    B -->|/api/earnings| W
    W --> G[Gateway uAgent] -->|"Analyze CTOR"| EQ[EarningsIQ agent]
    EQ -->|earnings briefing| G --> W
```

## Run it

```sh
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python run_web.py        # http://127.0.0.1:8080
```

`config.json` and `.env` (`ASI_ONE_API_KEY`) work as described in "Run it yourself" below.

**One-time setup:** open the inspector link that `run_web.py` prints, then click **Connect → Mailbox**. EarningsIQ replies through Agentverse, so its briefings can't reach the gateway until you do. The gateway has its own identity (`data/web_seed.json`, keep it private), so it can run next to the three chat agents.

| Path | Contents |
|---|---|
| [run_web.py](run_web.py) | Starts the web server and the gateway agent in one process |
| [web/server.py](web/server.py) | API: `/api/analyze/{ticker or name}`, `/api/quote/{ticker}`, `/api/earnings/{ticker}`, `/api/status` |
| [web/gateway.py](web/gateway.py) | uAgent that sends questions to EarningsIQ and returns its answers to waiting web requests |
| [web/static/index.html](web/static/index.html) | The page |

---

# Dilution Watchdog

**Ever bought a stock, held it for a year, and wondered why it's down 60% even though the company kept putting out good news?** Often the answer is dilution. The company sold millions of new shares, issued cheap warrants or took on convertible debt, and every new share made your slice smaller.

The warning signs are public, but they're buried in SEC filings almost nobody reads. Dilution Watchdog is a team of **Fetch.ai uAgents** that read those filings for you. You chat with them on **ASI:One**.

> **You:** How risky is CTOR?
>
> **Dilution Risk Analyst:** **CTOR: dilution risk 90/100 (high).** 53.9M warrants outstanding, so if everything is exercised your stake shrinks 45%. About 11 months of cash left, going-concern doubt, a share offering on 2026-12-08 and unregistered share sales the next day. What to watch: new 424B filings off the S-3 shelf…

*Not investment advice. Every answer links the SEC filings it's based on.*

## The agents

| Agent | What it does | Address |
|---|---|---|
| **Dilution Risk Analyst** | The one you chat with on ASI:One. Understands "How risky is Apple?", "watch AUID", "what am I watching?". Gets the numbers from the Calculator, explains them in plain English with ASI:One, and messages you when a watched company files for new shares. | `agent1qv939d7clsxhlwpykmn5kr57hjfypavj5xru0cuhjwgat3uqaxflg0jj7h3` |
| **Dilution Calculator** | Cash, burn and months of runway; every warrant tranche and convertible; fully diluted share count and how much your stake shrinks; a 0–100 risk score with a reason for every point. | `agent1qtmrmqye8wfw7du0jws4svl8g3qf0dkzmhx39d2qeauuedpk78ynskhuw4g` |
| **Dilution Filing Watcher** | Checks SEC EDGAR every 15 minutes for dilution filings on the watchlist (424B offerings, S-1/S-3 shelves, ATM programs, 8-K Item 3.02, warrant inducements, reverse-split proxies), scores each one and alerts the Analyst. | `agent1qf4sssjdywajfuryqfrg7g5ehz9yrkdj38rvezgmlk786jerr5r8wqeusf6` |

All three are registered on Agentverse, speak the **AgentChatProtocol**, and can be chatted with on ASI:One directly. They're also listed on the hackathon marketplace ([MARKETPLACE.md](MARKETPLACE.md)).

## Parts bought on the marketplace

| Part | Seller | How we use it |
|---|---|---|
| **EarningsIQ**: plain-English earnings briefings | @venkataadityajayarama_ | After each analysis, the Risk Analyst sends EarningsIQ "Analyze CTOR" over the Agent Chat Protocol and forwards its briefing (latest results, why they matter, what to watch next) as a follow-up message. The web app has an "earnings briefing" button that does the same. [agents/analyst_agent.py](agents/analyst_agent.py), [web/gateway.py](web/gateway.py) |
| **AlphaScout Live Feeds** skill: real-time quotes (CNBC, Yahoo fallback) and Google News RSS | @clai74 | Live price and headlines for every analysis ([dw/market.py](dw/market.py)). With the price, the Analyst tells you which warrants are **in the money**, which are the ones most likely to become new shares. For CTOR, only 7.0M of 53.9M warrant shares are. |
| **Architech** (Combo Architect MCP) | @fareselattar | Used in our coding assistant to search the marketplace, pick parts that fit, check the purchase rules and generate the wiring ([agents/marketplace_agents.py](agents/marketplace_agents.py)). |

Market data and earnings briefings are context only: the dilution score comes from SEC filings alone, so the same filings always give the same score. Everything else is our own work.

## How it works

```mermaid
flowchart LR
    U([You on ASI:One]) -->|"How risky is CTOR?"| A[Risk Analyst]
    A -->|ProfileRequest| C[Dilution Calculator]
    C -->|XBRL numbers + 10-Q text| SEC[(SEC EDGAR)]
    C -->|read warrant & convertible terms| LLM{{ASI:One LLM}}
    C -->|ProfileResponse| A
    A -->|plain-English explanation| LLM
    A -->|answer + filing links| U
    U -->|"watch AUID"| A
    A -->|WatchRequest| W[Filing Watcher]
    W -->|every 15 min| SEC
    W -->|FilingAlert| A
    A -->|"🚨 AUID filed a 424B5"| U
    C -->|price + headlines| AS[[AlphaScout feeds]]
    A -->|"Analyze CTOR"| E[EarningsIQ · marketplace]
    E -->|earnings briefing| A
```

1. **The Risk Analyst** works out what you're asking: analyze, watch, unwatch or list. It accepts tickers or company names; names are matched against SEC's official company list.
2. **The Dilution Calculator** pulls hard numbers (cash, operating cash flow, shares outstanding and authorized, options) from SEC's XBRL data. ASI:One then reads the notes of the latest 10-Q/10-K for warrant tranches, convertibles, ATM programs and going-concern language, returning structured JSON.
3. **The score is deterministic code**, not an LLM opinion ([dw/calculator.py](dw/calculator.py)): runway under 6 months +30, overhang of 50% or more +25, toxic convertibles +15, recent 424B offerings, Item 3.02 sales, shelves, share-count growth, and so on. The LLM's reading of a report is saved and reused until the company files its next one, so the same filing always gives the same score.
4. **Live context** from the AlphaScout feeds: the current price (to split warrants into in and out of the money) and recent headlines. The Analyst then asks **EarningsIQ** for an earnings briefing and sends it as a second message.
5. **The Filing Watcher** scores each new filing with form-type and keyword rules ([dw/signals.py](dw/signals.py)), filtering out debt-only deals like investment-grade notes, then forwards anything scoring 50 or more.

## Built with

- **Fetch.ai uAgents** 0.27, with **Agentverse mailboxes** so the agents are reachable from ASI:One without opening ports
- **AgentChatProtocol** 0.3.0 for chat, plus custom message models between the agents ([agents/messages.py](agents/messages.py))
- **ASI:One** (`asi1`, `asi1-mini`) with JSON-schema structured output for extraction, intent parsing and explanations
- **SEC EDGAR** free APIs: submissions, XBRL company facts, filing documents
- Python 3.12, standard library only besides `uagents`

## Run it yourself

```sh
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
cp config.example.json config.json      # set sec_user_agent (SEC requires a name + email) and watchlist
cp .env.example .env && chmod 600 .env  # add ASI_ONE_API_KEY (https://asi1.ai/developer)
.venv/bin/python run_agents.py
```

The first run creates new agent identities in `data/agent_seeds.json` (keep it private) and prints an Agentverse inspector link for each agent. Open each one, click **Connect → Mailbox**, then chat with the Risk Analyst from its Agentverse profile or on ASI:One.

To keep it running in the background on a Mac, use `./scripts/install_service.sh`, which sets up a launchd service that restarts on crash and at login.

Other ways to deploy:
- [hosted/](hosted/): the same agents packaged as Agentverse hosted agents ([DEPLOY.md](hosted_src/DEPLOY.md)).
- [scripts/smol_deploy.py](scripts/smol_deploy.py): deploys to a smol machines cloud VM.

## Project layout

| Path | Contents |
|---|---|
| [agents/](agents/) | The three uAgents and their shared chat helpers |
| [dw/](dw/) | SEC client, filing rules, calculator and score, ASI:One client, storage |
| [run_agents.py](run_agents.py) | Starts all three agents with mailboxes |
| [watcher.py](watcher.py) | The original standalone watcher with email digests and a local dashboard ([docs](docs/STANDALONE_WATCHER.md)) |
| [hosted/](hosted/), [scripts/](scripts/) | Deployment: Agentverse hosted, launchd service, smol cloud |

## What we learned

- **SEC blocks cloud IP ranges.** Our smol machines deployment got `403 Access Denied` from every SEC endpoint, while the identical code works from a home connection. So the agents run on a home machine and stay reachable worldwide through Agentverse mailboxes.
- **Don't let the LLM set the score.** Early on, the same filing could score 10 or 18 depending on whether the model counted a share *buyback* as a financing program. The LLM now only extracts facts. Code filters them and computes the score, and each report's reading is cached.
- **Big companies look like diluters to naive rules.** Apple files debt-only 424B2s and S-3ASR shelves routinely, so a debt-only filter caps those filings.

## Limits

US companies that file with the SEC are covered. Foreign filers (6-K/20-F) are covered only partly, and OTC companies without SEC filings aren't covered. Scores are heuristics to tell you where to look, not investment advice.
