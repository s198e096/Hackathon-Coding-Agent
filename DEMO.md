# Demo script (2–3 minutes)

**Before recording**
- The agents are running: `tail -3 data/service.log` shows a recent "Checked … tickers" line.
- Warm up the answers once so they come back fast on camera: ask "How risky is CTOR?" and "How risky is Apple?" about 10 minutes before recording.
- Open these tabs: ASI:One chat with the Risk Analyst, the Agentverse profile of the Risk Analyst, and the GitHub repo.
- Unwatch the demo ticker first ("stop watching AUID"), so "watch AUID" looks fresh.

---

### 0:00–0:20 · The hook
**Show:** a stock chart that falls off a cliff, or just your face.

**Say:** "Ever bought a stock, held it for a year, and wondered why it's down 60% even though the company kept putting out good news? A lot of the time it's dilution: the company quietly sold millions of new shares. The warning signs were in SEC filings the whole time. Nobody reads those. So we built agents that do."

### 0:20–0:45 · What it is
**Show:** the architecture diagram in the README.

**Say:** "Dilution Watchdog is three Fetch.ai uAgents registered on Agentverse. The Filing Watcher monitors SEC EDGAR. The Dilution Calculator crunches cash runway, warrants and convertibles. And the Risk Analyst is the one you talk to, on ASI:One."

### 0:45–1:45 · The main demo: a risky stock
**Show:** ASI:One, chatting with the Risk Analyst. Type:
> How risky is CTOR?

**Say while it answers:** "Behind the scenes the Analyst asks the Calculator, which pulls the numbers from SEC's XBRL data and has ASI:One read the warrant and convertible notes out of the latest 10-Q."

**When the answer appears, point at:**
- "90 out of 100, high risk."
- "53.9 million warrants: if they're all exercised, your stake shrinks 45%."
- "About 11 months of cash, and going-concern doubt."
- "This line uses the live price from AlphaScout, a skill we bought on the marketplace: at 66 cents, only 7 million of those warrants are in the money. The big blocks at 90 cents aren't, yet."
- "And it found the news: a $7 million offering on December 7th."

**A minute later the second message arrives. Say:** "The Analyst also asked EarningsIQ, an earnings agent we bought from another team, for the latest results. That matters here: companies often sell shares right after they report. That's agents from three different teams working together over the Fetch.ai chat protocol."

### 1:45–2:00 · A safe stock, by name
**Type:**
> How risky is Apple?

**Say:** "You can use company names too. Apple comes back low: it's cash-flow positive with no warrants. The score is calculated by code, not by the AI, so the same filing always gives the same score."

### 2:00–2:25 · Watching
**Type:**
> watch AUID

**Say:** "Now the Filing Watcher checks AUID every 15 minutes. When it files an offering, I get a message right here in ASI:One." Then type:
> what am I watching?

**Optional:** show an earlier alert message if you have one, or the email digest.

### 2:25–2:50 · Marketplace and wrap-up
**Show:** the marketplace listings, then the GitHub repo's "Parts bought on the marketplace" table.

**Say:** "Our three agents are listed on the hackathon marketplace, and we bought three parts from other teams: EarningsIQ for earnings briefings, AlphaScout for live prices and news, and Combo Architect, which helped us pick and wire them in. The code's on GitHub. Dilution Watchdog: read the filings before they read you."

---

**If EarningsIQ doesn't answer within about 2 minutes,** skip that line; the main answer stands on its own.

**If something goes wrong on camera:** the first question about a new ticker takes up to about 30 seconds, because it reads the whole 10-Q. Cut that wait in editing, or ask about tickers you already warmed up.
