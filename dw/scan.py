"""Database-free filing scan, for the Agentverse-hosted Filing Watcher.

Same rules as checker.py, but state is just the list of filings already seen, which the
hosted agent keeps in its Agentverse storage.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from .notify import ai_facts
from .signals import is_relevant, needs_text, score_filing

MAX_SEEN = 300


def scan_ticker(sec, ticker: str, seen: Optional[list], lookback_days: int = 14,
                alert_days: int = 3, min_score: int = 50, analyzer=None,
                shares: Optional[int] = None, log=print) -> tuple[list[dict], list[str]]:
    """Return (alerts for new dilution filings, updated seen-accession list)."""
    tmap = sec.ticker_map()
    if ticker not in tmap:
        log(f"{ticker}: not in SEC ticker list")
        return [], seen or []
    cik, company = tmap[ticker]
    seen_set = set(seen or [])
    new_seen = list(seen or [])
    cutoff = (date.today() - timedelta(days=lookback_days)).isoformat()
    alert_since = (date.today() - timedelta(days=alert_days)).isoformat()
    alerts = []

    for f in sec.recent_filings(cik):
        if f["filingDate"] < cutoff:
            break
        acc, form = f["accessionNumber"], f["form"]
        if acc in seen_set:
            continue
        doc = f.get("primaryDocument") or ""
        url = sec.doc_url(cik, acc, doc) if doc else sec.index_url(cik, acc)
        text = None
        if is_relevant(form) and doc and needs_text(form):
            try:
                text = sec.doc_text(url)
            except Exception as e:
                log(f"{ticker}: couldn't read {form} {acc}: {e}")
                continue  # not marked seen, so it is retried next pass
        new_seen.append(acc)
        seen_set.add(acc)
        if not is_relevant(form):
            continue
        score, reasons = score_filing(form, f.get("items", ""), text)
        if score < min_score or f["filingDate"] < alert_since:
            continue

        alert = {"ticker": ticker, "company": company, "form": form, "filed": f["filingDate"],
                 "url": url, "score": score, "headline": "; ".join(reasons), "facts": ""}
        if analyzer and text is not None:
            try:
                full = sec.doc_text(url, lower=False)
                extras = []
                if form in ("8-K", "8-K/A", "6-K"):
                    for ex in sec.exhibit_urls(cik, acc)[:2]:
                        extras.append((ex.rsplit("/", 1)[-1], sec.doc_text(ex, lower=False)))
                a, _ = analyzer.analyze(ticker=ticker, company=company, form=form,
                                        filed=f["filingDate"], url=url, text=full,
                                        rule_reasons=reasons, shares_outstanding=shares,
                                        extra_docs=extras)
                alert.update(score=a["risk_score"], headline=a["headline"], facts=ai_facts(a))
            except Exception as e:
                log(f"{ticker}: AI analysis failed, using rules: {e}")
        if alert["score"] >= min_score:
            alerts.append(alert)
            log(f"{ticker}: ALERT {form} {f['filingDate']} score {alert['score']}")

    return alerts, new_seen[-MAX_SEEN:]


def dilution_history(sec, ticker: str, days: int = 180, max_docs: int = 40, log=print) -> dict:
    """Rule-scored dilution filings for one ticker over the last `days` (stateless lookup)."""
    tmap = sec.ticker_map()
    if ticker not in tmap:
        return {"ticker": ticker, "error": f"{ticker} isn't in SEC's ticker list."}
    cik, company = tmap[ticker]
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    rows, fetched = [], 0
    for f in sec.recent_filings(cik):
        if f["filingDate"] < cutoff:
            break
        form = f["form"]
        if not is_relevant(form):
            continue
        doc = f.get("primaryDocument") or ""
        url = sec.doc_url(cik, f["accessionNumber"], doc) if doc else sec.index_url(cik, f["accessionNumber"])
        text = None
        if doc and needs_text(form) and fetched < max_docs:
            try:
                text = sec.doc_text(url)
                fetched += 1
            except Exception as e:
                log(f"{ticker}: couldn't read {form}: {e}")
        score, reasons = score_filing(form, f.get("items", ""), text)
        if score:
            rows.append({"form": form, "filed": f["filingDate"], "score": score,
                         "reasons": reasons, "url": url})
    return {"ticker": ticker, "company": company, "days": days, "filings": rows}


def format_history(h: dict, limit: int = 10) -> str:
    if h.get("error"):
        return h["error"]
    rows = [r for r in h["filings"] if r["score"] >= 30]
    if not rows:
        return (f"**{h['ticker']} · {h['company']}**: no dilution-related filings in the last "
                f"{h['days']} days. 👍")
    top = max(r["score"] for r in rows)
    lines = [f"**{h['ticker']} · {h['company']}: {len(rows)} dilution filing(s) in the last "
             f"{h['days']} days** (highest score {top})", ""]
    for r in rows[:limit]:
        icon = "🔴" if r["score"] >= 75 else "🟠" if r["score"] >= 50 else "⚪"
        lines.append(f"{icon} {r['filed']} **{r['form']}** ({r['score']}): {r['reasons'][0]}"
                     + (f" +{len(r['reasons']) - 1} more" if len(r["reasons"]) > 1 else "")
                     + f"\n   {r['url']}")
    if len(rows) > limit:
        lines.append(f"…and {len(rows) - limit} more.")
    lines.append("\nScores are keyword/form rules on SEC filings. Not investment advice.")
    return "\n".join(lines)
