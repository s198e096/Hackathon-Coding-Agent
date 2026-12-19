# Standalone watcher and dashboard

The original single-process watcher (`watcher.py`): polls SEC for a watchlist, emails a digest and serves a local dashboard. The Filing Watcher agent reuses its code.

## Setup

0. Set up `.venv` as in the main README's quick start.
1. `cp config.example.json config.json`, then edit:
   - `watchlist`: your tickers
   - `sec_user_agent`: your name and email (SEC requires one to identify API users)
   - `email`: your SMTP settings. For Gmail, turn on 2-step verification, create an
     **App Password** (Google Account → Security → App passwords), and use
     `smtp.gmail.com`, port `587`.
2. Put the SMTP password in an environment variable (it is never stored in the config):
   ```sh
   export DW_SMTP_PASSWORD='your-app-password'
   ```
2b. For AI analysis, set an ASI:One API key (https://asi1.ai/dashboard/api-keys):
   `export ASI_ONE_API_KEY='...'`. Without it everything runs on rules only.
3. Test email: `.venv/bin/python watcher.py test-email`
4. Run: `.venv/bin/python watcher.py run`. This polls every `poll_minutes` and opens the dashboard
   at http://127.0.0.1:8765.

Other commands: `check` (one pass, then exit; good for cron), `serve` (dashboard only),
and `--no-email` (log alerts instead of sending them).

## What gets flagged

| Signal | Source | Score |
|---|---|---|
| Registered direct offering | 8-K / 424B text | 85 |
| Prospectus supplement: shelf takedown | 424B5 | 80 |
| Final prospectus for a priced offering | 424B4 | 80 |
| At-the-market (ATM) program | 8-K / S-3 / 424B text | 75 |
| Underwritten offering | text | 75 |
| Unregistered equity sale | 8-K Item 3.02 | 70 |
| Pre-funded warrants, warrant inducement, equity line (ELOC) | text | 70 |
| New S-1 / F-1 registration | form | 65 |
| Registration declared effective | EFFECT | 65 |
| Securities purchase agreement | text | 65 |
| Shelf registration | S-3 / F-3 | 60 |
| Proposal to increase authorized shares | proxy text | 60 |
| Private placement, convertible notes | text | 55 |
| Reverse stock split | proxy / 8-K text | 50 |
| Form D private placement | form | 40 |
| Listing deficiency, going-concern doubt | 8-K text | 35 |
| Shares outstanding up ≥10% since the previous report | XBRL cover data | own alert |

A filing's score is its strongest signal plus 5 points for each additional signal (capped
at 99). Filings scoring at or above `min_alert_score` (default 50), and filed in the last
`alert_max_age_days`, are emailed in one digest per poll. On the first run, older filings
from the past `lookback_days` fill the dashboard without triggering email.

These are keyword and form-type heuristics, not investment advice. Large companies file
S-3ASR shelves and convertible notes routinely, so always open the filing to confirm.

## AI analysis

| Setting (`ai` in config.json) | Default | Meaning |
|---|---|---|
| `enabled` | true | Turn AI analysis on or off |
| `model` | asi1 | ASI:One model (asi1-mini, asi1, asi1-ultra) |
| `min_rule_score` | 40 | Only filings the rules scored at least this high are sent to ASI:One |
| `max_age_days` | 14 | Only filings this recent are analyzed (bounds the first-run backfill) |
| `monthly_budget_usd` | 20 | AI stops for the month once estimated spend reaches this |

Each analysis costs well under a cent on asi1 ($0.50 / $1.90 per million tokens); long
prospectuses are trimmed to the cover, offering summary and dilution sections. For an 8-K, the press-release
exhibit is included because the deal terms are usually there. Filings that come in while
no key is set are analyzed on the next check after you add one.

## Run it in the background (macOS)

Use `nohup .venv/bin/python watcher.py run --no-browser > /dev/null 2>&1 &`, or a launchd agent.
Logs go to `data/watcher.log`; state is kept in `data/watcher.db`.
