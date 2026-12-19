# Dilution Risk Analyst

![tag:finance](https://img.shields.io/badge/finance-3D8BD3) ![tag:sec-filings](https://img.shields.io/badge/sec--filings-3D8BD3) ![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)

A dilution watchdog for small-cap investors. Retail investors lose money when a company
quietly sells new shares, issues convertible notes that pay out in discounted stock, or does
a reverse split before raising cash. The warning signs are public, but they sit in SEC
filings most people never read. This agent reads them for you.

## What you can ask

- **"How risky is CTOR?"**: a 0–100 dilution risk score with the reasons, for example:
  - "$16.6M cash, burning $4.7M a quarter: about 11 months of cash left"
  - "53.9M warrant shares: if everything is exercised, your stake shrinks by 44%"
  - "Filed an S-3, which lets it sell new shares at any time once effective"
- **"Watch AUID"**: get a chat message when the company files for a share sale
- **"Stop watching AUID"**, **"What am I watching?"**

## How it works

Three agents work together:

1. **Filing Watcher** polls SEC EDGAR every 15 minutes for dilution filings on the watchlist
   (S-1/S-3 shelves, 424B prospectuses, 8-K Item 3.02, ATM programs, warrant inducements,
   authorized-share and reverse-split proxies) and scores each one.
2. **Dilution Calculator** pulls cash, burn, share counts and options from SEC XBRL data,
   reads warrant and convertible terms from the latest 10-Q/10-K with ASI:One, then computes
   months of cash left and fully diluted ownership.
3. **Risk Analyst** (this agent) explains the result in plain English and pushes alerts.

Data: SEC EDGAR (free, public). LLM: ASI:One. Not investment advice.
