# Dilution Filing Watcher

![tag:finance](https://img.shields.io/badge/finance-3D8BD3) ![tag:sec-filings](https://img.shields.io/badge/sec--filings-3D8BD3) ![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)

Monitors SEC EDGAR for filings that signal a company is about to issue, or has just issued, new shares.

**Chat with it:** send a ticker, for example **"CTOR"** or **"what has AUID filed?"**. It lists the company's
dilution-related filings from the last 6 months, each scored 0–100 with the reason and a link:

- 🔴 Share offerings: 424B5/424B4 prospectuses, registered directs, underwritten offerings, ATM sales
- 🔴 Unregistered equity sales (8-K Item 3.02), warrant inducements, equity lines, pre-funded warrants
- 🟠 Shelf registrations (S-1, S-3) that let the company sell shares at any time
- 🟠 Proxies to increase authorized shares or do a reverse split

It also polls a watchlist every 15 minutes and sends new dilution filings to the
**Dilution Risk Analyst**, which alerts subscribed users.

Part of a three-agent dilution watchdog (Filing Watcher → Dilution Calculator → Risk Analyst).
Data: SEC EDGAR (free, public). Not investment advice.
