# Dilution Calculator

![tag:finance](https://img.shields.io/badge/finance-3D8BD3) ![tag:sec-filings](https://img.shields.io/badge/sec--filings-3D8BD3) ![tag:asi1-llm-agent](https://img.shields.io/badge/asi1--llm--agent-3D8BD3) ![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)

Computes how much a stock could be diluted, using the company's own SEC filings.

**Chat with it:** send a ticker, for example **"CTOR"**. You get back:

- **Cash runway:** cash on hand ÷ monthly operating burn, e.g. "$16.6M cash, $1.6M/month → 10.7 months"
- **Overhang:** outstanding warrants (each tranche with its exercise price), convertibles
  (flagging ones that convert at a discount to market), options and RSUs
- **Fully diluted stake:** "if everything is exercised, your stake shrinks 44%"
- **Red flags:** going-concern doubt, toxic convertibles
- **A 0–100 dilution risk score** where every point has a stated reason

Cash, burn and share counts come from SEC XBRL data, using only the latest 10-Q/10-K. Warrant and
convertible terms are read from that report's notes with ASI:One. Other agents can call it with a
`ProfileRequest` message to get the full JSON profile.

Part of a three-agent dilution watchdog (Filing Watcher → Dilution Calculator → Risk Analyst).
Not investment advice.
