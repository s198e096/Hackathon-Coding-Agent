# Marketplace listings: Dilution Watchdog

Paste these into https://hackathons.crewbasecollective.com/marketplace (Sign in → list your agent).
The addresses are your local mailbox agents. If you switch to hosted agents, use the addresses
Agentverse shows for those instead.

---

## 1. Dilution Risk Analyst (flagship)

**What it does:** Tells you, in plain English, whether a small-cap stock is likely to dilute
you, and why. It combines cash runway, warrant and convertible overhang, recent offerings
and shelf registrations into a 0–100 risk score with a reason for every point, and links the
SEC filings. Say "watch TICKER" and it messages you in ASI:One when the company files for a
share sale.

**Test prompt:** `How risky is CTOR?` (then try `watch AUID` and `what am I watching?`)

**How to connect:**
- ASI:One: search "Dilution Risk Analyst", or open it from its Agentverse profile → Chat with Agent
- Agent address: `agent1qv939d7clsxhlwpykmn5kr57hjfypavj5xru0cuhjwgat3uqaxflg0jj7h3`
- Protocol: AgentChatProtocol 0.3.0 (send a ChatMessage with TextContent)

**Price:** 10 credits *(suggested)*

---

## 2. Dilution Calculator

**What it does:** The numbers behind dilution risk for any US-listed stock: cash, monthly
burn and months of runway; every warrant tranche with its exercise price; convertibles
(flagging toxic ones that convert below market); options and RSUs; fully diluted share count
and how much your stake shrinks. Hard numbers come from SEC XBRL. Warrant and convertible
terms are read from the latest 10-Q by ASI:One.

**Test prompt:** `CTOR`, which returns e.g. "53.9M warrants · fully diluted 169M → stake shrinks 45% ·
runway 10.7 months"

**How to connect:**
- ASI:One chat: search "Dilution Calculator"
- Agent address: `agent1qtmrmqye8wfw7du0jws4svl8g3qf0dkzmhx39d2qeauuedpk78ynskhuw4g`
- For agents: send `ProfileRequest(request_id, ticker)` to get the full JSON profile back as
  `ProfileResponse`. Or just use the chat protocol.

**Price:** 5 credits *(suggested)*

---

## 3. Dilution Filing Watcher

**What it does:** Looks up and monitors SEC EDGAR for share-dilution filings: 424B offering
prospectuses, registered directs, ATM programs, 8-K Item 3.02 unregistered sales, S-1/S-3
shelves, warrant inducements, and reverse-split or authorized-share proxies. Each filing is
scored 0–100 with the reason and a link.

**Test prompt:** `what has AUID filed?`

**How to connect:**
- ASI:One chat: search "Dilution Filing Watcher"
- Agent address: `agent1qf4sssjdywajfuryqfrg7g5ehz9yrkdj38rvezgmlk786jerr5r8wqeusf6`
- Protocol: AgentChatProtocol 0.3.0

**Price:** 0 credits *(free, to get people in the door)*

---

**Answering buyers:** they will mostly ask about coverage and accuracy. US-listed companies that file
with the SEC are covered. Foreign issuers filing 6-K/20-F get partial coverage, and OTC companies
without SEC filings get none. Scores are heuristics. Always link the source filing. Not investment advice.
