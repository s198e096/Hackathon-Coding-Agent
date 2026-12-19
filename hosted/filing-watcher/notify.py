"""Email alerts (SMTP; works with Gmail app passwords, Outlook, Fastmail, etc.)."""
from __future__ import annotations

import html
import os
import smtplib
import ssl
from email.message import EmailMessage


def _pct(v) -> str:
    return "n/a" if v is None else f"{v:+.1f}%"


def _money(v) -> str:
    if v is None:
        return ""
    return f"${v/1e9:.2f}B" if v >= 1e9 else f"${v/1e6:.1f}M" if v >= 1e6 else f"${v:,.0f}"


def ai_facts(ai: dict) -> str:
    """Compact deal facts from an AI analysis, e.g. '4.2M shares @ $1.10 · $4.6M · 31% dilution'."""
    bits = []
    if ai.get("shares_offered"):
        sh = ai["shares_offered"]
        bits.append(f"{sh/1e6:.2f}M shares" if sh >= 1e5 else f"{sh:,.0f} shares")
    if ai.get("price_per_share"):
        bits.append(f"@ ${ai['price_per_share']:,.4g}")
    if ai.get("gross_proceeds_usd"):
        bits.append(f"{_money(ai['gross_proceeds_usd'])} raised")
    elif ai.get("program_size_usd"):
        bits.append(f"up to {_money(ai['program_size_usd'])}")
    if ai.get("dilution_pct") is not None:
        d = f"{ai['dilution_pct']:.1f}% dilution"
        if ai.get("dilution_pct_with_warrants") and ai["dilution_pct_with_warrants"] > ai["dilution_pct"]:
            d += f" ({ai['dilution_pct_with_warrants']:.1f}% with warrants)"
        bits.append(d)
    if ai.get("pricing_note"):
        bits.append(ai["pricing_note"])
    return " · ".join(bits)


def build_digest(filings: list[dict], share_alerts: list[dict]) -> tuple[str, str, str]:
    tickers = sorted({f["ticker"] for f in filings} | {s["ticker"] for s in share_alerts})
    top = max([f.get("eff_score", f["score"]) for f in filings] + [0])
    subject = f"[Dilution Watch] {', '.join(tickers)}"
    if top:
        subject += f" (top risk {top})"

    text_lines, rows = [], []
    for f in sorted(filings, key=lambda x: -x.get("eff_score", x["score"])):
        sc = f.get("eff_score", f["score"])
        ai = f.get("ai")
        facts = ai_facts(ai) if ai else ""
        summary = ai["headline"] if ai else "; ".join(f["reasons"])
        text_lines.append(
            f"{f['ticker']}  score {sc}  {f['form']} filed {f['filed']}\n"
            f"  {summary}\n" + (f"  {facts}\n" if facts else "") +
            (f"  Red flags: {'; '.join(ai['red_flags'])}\n" if ai and ai['red_flags'] else "") +
            f"  {f['url']}\n")
        color = "#b42318" if sc >= 75 else "#b54708" if sc >= 50 else "#475467"
        detail = html.escape(summary)
        if facts:
            detail += f"<br><span style='color:#475467'>{html.escape(facts)}</span>"
        if ai and ai["red_flags"]:
            detail += (f"<br><span style='color:#b42318'>Red flags: "
                       f"{html.escape('; '.join(ai['red_flags']))}</span>")
        if not ai:
            detail += "<br><span style='color:#98a2b3'>(rules only, no AI analysis)</span>"
        rows.append(
            f"<tr><td style='padding:6px 10px'><b>{html.escape(f['ticker'])}</b></td>"
            f"<td style='padding:6px 10px;color:{color}'><b>{sc}</b></td>"
            f"<td style='padding:6px 10px'>{html.escape(f['form'])}<br>"
            f"<span style='color:#667085'>{f['filed']}</span></td>"
            f"<td style='padding:6px 10px'>{detail}</td>"
            f"<td style='padding:6px 10px'><a href='{html.escape(f['url'])}'>filing</a></td></tr>")
    for s in share_alerts:
        text_lines.append(
            f"{s['ticker']}  shares outstanding {s['latest']:,} as of {s['latest_end']} "
            f"({_pct(s['prev_pct'])} vs previous report, {_pct(s['yoy_pct'])} YoY)\n")
        rows.append(
            f"<tr><td style='padding:6px 10px'><b>{html.escape(s['ticker'])}</b></td>"
            f"<td style='padding:6px 10px;color:#b42318'><b>shares</b></td>"
            f"<td style='padding:6px 10px'>{s['latest_end']}</td>"
            f"<td colspan=2 style='padding:6px 10px'>Shares outstanding {s['latest']:,}: "
            f"{_pct(s['prev_pct'])} vs previous report, {_pct(s['yoy_pct'])} YoY</td></tr>")

    text = "New dilution signals\n\n" + "\n".join(text_lines)
    body = (
        "<div style='font-family:-apple-system,Segoe UI,Arial,sans-serif;font-size:14px'>"
        "<p>New dilution signals on your watchlist:</p>"
        "<table style='border-collapse:collapse' border='1' bordercolor='#eaecf0'>"
        "<tr style='background:#f9fafb'><th>Ticker</th><th>Score</th><th>Form</th>"
        "<th>Why</th><th></th></tr>" + "".join(rows) + "</table>"
        "<p style='color:#667085;font-size:12px'>Scores are heuristics from SEC filings, "
        "not investment advice. Read the filing before acting.</p></div>")
    return subject, text, body


def send_email(cfg: dict, subject: str, text: str, html_body: str) -> None:
    e = cfg["email"]
    password = os.environ.get(e.get("password_env", "DW_SMTP_PASSWORD")) or e.get("password")
    if not password:
        raise RuntimeError(f"SMTP password missing: set the {e.get('password_env')} "
                           "environment variable.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = e.get("from") or e["username"]
    msg["To"] = ", ".join(e["to"])
    msg.set_content(text)
    msg.add_alternative(html_body, subtype="html")
    ctx = ssl.create_default_context()
    if e.get("use_ssl"):
        with smtplib.SMTP_SSL(e["smtp_host"], int(e["smtp_port"]), context=ctx, timeout=30) as s:
            s.login(e["username"], password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(e["smtp_host"], int(e["smtp_port"]), timeout=30) as s:
            s.starttls(context=ctx)
            s.login(e["username"], password)
            s.send_message(msg)
