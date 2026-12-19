"""One polling pass: pull new filings for each watchlist ticker, score them, email alerts."""
from __future__ import annotations

import threading
from datetime import date, datetime, timedelta

from .notify import build_digest, send_email
from .sec import SECClient
from .signals import is_relevant, needs_text, score_filing, share_change
from .store import Store

_run_lock = threading.Lock()


def check(cfg: dict, sec: SECClient, store: Store, send: bool = True, log=print) -> dict:
    if not _run_lock.acquire(blocking=False):
        log("A check is already running; skipping.")
        return {"skipped": True}
    try:
        return _check(cfg, sec, store, send, log)
    finally:
        _run_lock.release()


_analyzer = None
_ai_error_logged = False


def _get_analyzer(cfg, log):
    """Create the ASI:One analyzer once; return None if AI is off or unavailable."""
    global _analyzer, _ai_error_logged
    ai_cfg = cfg.get("ai", {})
    if not ai_cfg.get("enabled"):
        return None
    if _analyzer is None:
        try:
            from .ai import Analyzer
            _analyzer = Analyzer(ai_cfg)
        except Exception as e:
            if not _ai_error_logged:
                log(f"  AI analysis unavailable, using rules only: {e}")
                _ai_error_logged = True
            return None
    return _analyzer


def _check(cfg, sec, store, send, log) -> dict:
    tmap = sec.ticker_map()
    ai_cfg = cfg.get("ai", {})
    analyzer = _get_analyzer(cfg, log)
    ai_min = int(ai_cfg.get("min_rule_score", 40))
    ai_since = (date.today() - timedelta(days=int(ai_cfg.get("max_age_days", 14)))).isoformat()
    ai_budget = float(ai_cfg.get("monthly_budget_usd", 20))
    month_start = date.today().replace(day=1).isoformat()
    ai_calls = 0
    shares_now: dict = {}
    today = date.today()
    cutoff = (today - timedelta(days=int(cfg.get("lookback_days", 60)))).isoformat()
    alert_since = (today - timedelta(days=int(cfg.get("alert_max_age_days", 3)))).isoformat()
    min_score = int(cfg.get("min_alert_score", 50))
    growth_pct = float(cfg.get("share_growth_alert_pct", 10))

    reviewed = flagged = 0
    share_alerts = []
    for ticker in [t.strip().upper() for t in cfg["watchlist"] if t.strip()]:
        if ticker not in tmap:
            log(f"  {ticker}: not found in SEC ticker list (delisted or OTC without filings?)")
            continue
        cik, company = tmap[ticker]
        try:
            s = share_change(sec.shares_outstanding(cik))
        except Exception as e:
            log(f"  {ticker}: share history unavailable: {e}")
            s = {"latest": None}
        try:
            filings = sec.recent_filings(cik)
        except Exception as e:  # keep going for other tickers
            log(f"  {ticker}: failed to load filings: {e}")
            continue
        for f in filings:
            if f["filingDate"] < cutoff:
                break  # newest first
            form, acc = f["form"], f["accessionNumber"]
            if not is_relevant(form) or store.known(acc):
                continue
            doc = f.get("primaryDocument") or ""
            url = sec.doc_url(cik, acc, doc) if doc else sec.index_url(cik, acc)
            text = None
            if doc and needs_text(form):
                try:
                    text = sec.doc_text(url)
                except Exception as e:
                    log(f"  {ticker}: couldn't read {form} {acc}: {e}")
                    continue  # retry next pass
            score, reasons = score_filing(form, f.get("items", ""), text)
            store.add_filing({
                "accession": acc, "ticker": ticker, "cik": cik, "company": company,
                "form": form, "filed": f["filingDate"], "accepted": f.get("acceptanceDateTime"),
                "url": url, "index_url": sec.index_url(cik, acc),
                "description": f.get("primaryDocDescription"), "score": score,
                "reasons": reasons, "alerted": 0,
            })
            reviewed += 1
            if score:
                flagged += 1
                log(f"  {ticker}: {form} {f['filingDate']} score {score} ({'; '.join(reasons)})")

        shares_now[ticker] = s.get("latest")
        if s["latest"]:
            store.upsert_shares(ticker, company, s)
            if ((s["prev_pct"] or 0) >= growth_pct
                    and (s.get("latest_filed") or "") >= alert_since
                    and store.shares_alerted_accn(ticker) != s["latest_accn"]):
                share_alerts.append({"ticker": ticker, **s})

    # AI pass: every rule-flagged, recent filing not analyzed yet (including ones that
    # arrived while AI was unavailable). Runs before alerts so emails carry the AI verdict.
    if analyzer:
        for row in store.needs_ai(ai_min, ai_since):
            if store.ai_spend(month_start) >= ai_budget:
                log(f"  AI monthly budget ${ai_budget:.2f} reached; using rules only.")
                break
            r = _run_ai(analyzer, sec, store, log, row, shares_now.get(row["ticker"]))
            if r == "auth":
                log("  AI skipped: no working ASI:One key. Set ASI_ONE_API_KEY; alerts use the "
                    "rules score meanwhile.")
                break
            if r:
                ai_calls += 1

    pending = store.pending_alerts(min_score, alert_since)
    result = {"reviewed": reviewed, "flagged": flagged, "ai_calls": ai_calls,
              "alert_rows": pending, "share_alerts": share_alerts,
              "alerts": len(pending) + len(share_alerts),
              "emailed": False}
    if pending or share_alerts:
        subject, text, body = build_digest(pending, share_alerts)
        if send and cfg.get("email", {}).get("enabled"):
            try:
                send_email(cfg, subject, text, body)
                store.mark_alerted([p["accession"] for p in pending])
                for sa in share_alerts:
                    store.set_shares_alerted(sa["ticker"], sa["latest_accn"])
                result["emailed"] = True
                log(f"  Emailed: {subject}")
            except Exception as e:
                log(f"  EMAIL FAILED (will retry next pass): {e}")
        else:
            log(f"  (email off) would send: {subject}")
    store.set_meta("last_check", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    log(f"Checked {len(cfg['watchlist'])} tickers: {reviewed} new filings reviewed, "
        f"{flagged} with dilution signals, {result['alerts']} alert(s) pending.")
    return result


def _run_ai(analyzer, sec, store, log, row, shares) -> bool:
    ticker, form, acc, cik = row["ticker"], row["form"], row["accession"], row["cik"]
    if not analyzer.has_credentials():
        return "auth"
    try:
        full = sec.doc_text(row["url"], lower=False)
        if not full:
            return False
        extras = []
        if form in ("8-K", "8-K/A", "6-K"):  # deal terms are often in the press release
            for ex_url in sec.exhibit_urls(cik, acc)[:2]:
                extras.append((ex_url.rsplit("/", 1)[-1], sec.doc_text(ex_url, lower=False)))
        a, cost = analyzer.analyze(ticker=ticker, company=row["company"], form=form,
                                   filed=row["filed"], url=row["url"], text=full,
                                   rule_reasons=row["reasons"], shares_outstanding=shares,
                                   extra_docs=extras)
        store.set_ai(acc, a, cost)
        log(f"  AI {ticker} {form} {row['filed']}: {a['risk_score']} | {a['headline']} (${cost:.3f})")
        return True
    except Exception as e:
        msg = str(e)
        if type(e).__name__ == "AuthError":
            return "auth"
        log(f"  AI analysis failed for {ticker} {form} {acc}: {type(e).__name__}: {msg[:300]}")
        return False
