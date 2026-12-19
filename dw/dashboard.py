"""Local web dashboard (http://127.0.0.1:8765) built on the standard library."""
from __future__ import annotations

import html
import json
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .notify import ai_facts
from .store import Store

CSS = """
:root{--bg:#f7f8fa;--card:#fff;--ink:#101828;--mute:#667085;--line:#eaecf0;
--hi:#b42318;--hi-bg:#fef3f2;--md:#b54708;--md-bg:#fffaeb;--lo:#475467;--lo-bg:#f2f4f7}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",
Roboto,sans-serif;background:var(--bg);color:var(--ink)}
header{display:flex;align-items:center;gap:16px;padding:18px 28px;background:var(--card);
border-bottom:1px solid var(--line)}h1{font-size:18px;margin:0}
.sub{color:var(--mute);font-size:13px}.grow{flex:1}
button{font:inherit;padding:7px 14px;border-radius:8px;border:1px solid var(--line);
background:var(--ink);color:#fff;cursor:pointer}button:disabled{opacity:.5}
main{padding:24px 28px;max-width:1300px;margin:auto}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px;margin-bottom:28px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;
text-decoration:none;color:inherit;display:block}.card:hover{border-color:#98a2b3}
.card.sel{outline:2px solid var(--ink)}
.tk{font-weight:700;font-size:16px}.co{color:var(--mute);font-size:12px;white-space:nowrap;
overflow:hidden;text-overflow:ellipsis}
.row{display:flex;justify-content:space-between;margin-top:8px;font-size:12px;color:var(--mute)}
.row b{color:var(--ink);font-weight:600}
.pill{display:inline-block;min-width:34px;text-align:center;padding:2px 8px;border-radius:999px;
font-weight:700;font-size:12px}
.hi{color:var(--hi);background:var(--hi-bg)}.md{color:var(--md);background:var(--md-bg)}
.lo{color:var(--lo);background:var(--lo-bg)}.up{color:var(--hi);font-weight:600}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);
border-radius:12px;overflow:hidden}th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);
vertical-align:top}th{font-size:12px;color:var(--mute);font-weight:600;background:#fcfcfd}
td.r{white-space:nowrap}.reasons span{display:inline-block;margin:0 6px 4px 0;padding:1px 8px;
border-radius:6px;background:var(--lo-bg);font-size:12px}
h2{font-size:15px;margin:0 0 10px;display:flex;gap:12px;align-items:baseline}
h2 a{font-size:12px;font-weight:400;color:var(--mute)}
.filters a{margin-right:10px;color:var(--mute);font-size:12px}.filters a.on{color:var(--ink);font-weight:600}
.empty{padding:30px;text-align:center;color:var(--mute)}
a{color:#175cd3}.hl{font-weight:600}.facts{color:var(--lo);margin-top:2px}
.flag{display:inline-block;margin:4px 6px 0 0;padding:1px 8px;border-radius:6px;font-size:12px;
color:var(--hi);background:var(--hi-bg)}details{margin-top:6px;font-size:12px;color:var(--mute)}
details p{margin:6px 0}.mute{color:var(--mute)}.tag{font-size:10px;font-weight:700;padding:1px 5px;
border-radius:4px;background:#eef4ff;color:#3538cd;vertical-align:middle}.tag.rules{background:var(--lo-bg);color:var(--lo)}.note{color:var(--mute);font-size:12px;margin-top:18px}
"""


def _cls(score: int) -> str:
    return "hi" if score >= 75 else "md" if score >= 50 else "lo"


def _pct(v) -> str:
    if v is None:
        return "–"
    return f"<span class='{'up' if v >= 10 else ''}'>{v:+.1f}%</span>"


def render(store: Store, cfg: dict, ticker: str = None, min_score: int = 1) -> str:
    e = html.escape
    since = (date.today() - timedelta(days=90)).isoformat()
    all_flags = store.flagged(min_score=1, limit=5000)
    shares = store.shares_all()
    watch = [t.strip().upper() for t in cfg["watchlist"] if t.strip()]

    cards = []
    def risk_of(t):
        recent = [f for f in all_flags if f["ticker"] == t and f["filed"] >= since]
        return max([f["eff_score"] for f in recent] + [0]), recent
    for t in sorted(watch, key=lambda t: -risk_of(t)[0]):
        risk, recent = risk_of(t)
        sh = shares.get(t, {})
        last = recent[0]["filed"] if recent else "–"
        cards.append(
            f"<a class='card{' sel' if t == ticker else ''}' href='/?ticker={e(t)}'>"
            f"<div style='display:flex;justify-content:space-between;align-items:center'>"
            f"<span class='tk'>{e(t)}</span><span class='pill {_cls(risk)}'>{risk}</span></div>"
            f"<div class='co'>{e(sh.get('company') or '')}</div>"
            f"<div class='row'><span>Signals (90d)</span><b>{len(recent)}</b></div>"
            f"<div class='row'><span>Last signal</span><b>{last}</b></div>"
            f"<div class='row'><span>Shares vs prev / YoY</span>"
            f"<b>{_pct(sh.get('prev_pct'))} / {_pct(sh.get('yoy_pct'))}</b></div></a>")

    rows = store.flagged(ticker=ticker, min_score=min_score, limit=500)
    trs = []
    for f in rows:
        chips = "".join(f"<span>{e(r)}</span>" for r in f["reasons"])
        ai = f["ai"]
        if ai:
            facts = ai_facts(ai)
            flags = "".join(f"<span class='flag'>{e(x)}</span>" for x in ai["red_flags"])
            cost = f" · ${f['ai_cost']:.3f}" if f.get("ai_cost") else ""
            why = (f"<div class='hl'>{e(ai['headline'])}</div>"
                   + (f"<div class='facts'>{e(facts)}</div>" if facts else "")
                   + (f"<div>{flags}</div>" if flags else "")
                   + f"<details><summary>AI reasoning &amp; rule matches</summary>"
                     f"<p>{e(ai['rationale'])}</p><div class='reasons'>{chips}</div>"
                     f"<p class='mute'>Rules score {f['score']} · {e(ai.get('model', ''))}"
                     f"{cost}</p></details>")
            badge = "<span class='tag'>AI</span>"
        else:
            why = f"<div class='reasons'>{chips}</div>"
            badge = "<span class='tag rules'>rules</span>"
        trs.append(
            f"<tr><td class='r'><b>{e(f['ticker'])}</b></td>"
            f"<td class='r'><span class='pill {_cls(f['eff_score'])}'>{f['eff_score']}</span> {badge}</td>"
            f"<td class='r'>{e(f['form'])}</td><td class='r'>{e(f['filed'])}</td>"
            f"<td>{why}</td>"
            f"<td class='r'><a href='{e(f['url'])}' target='_blank'>document</a> · "
            f"<a href='{e(f['index_url'])}' target='_blank'>index</a>"
            f"{' · emailed' if f['alerted'] else ''}</td></tr>")
    table = ("<table><tr><th>Ticker</th><th>Score</th><th>Form</th><th>Filed</th>"
             "<th>What's happening</th><th></th></tr>" + "".join(trs) + "</table>"
             if trs else "<div class='empty card'>No flagged filings match.</div>")

    base = f"/?ticker={e(ticker)}&" if ticker else "/?"
    filters = "".join(
        f"<a class='{'on' if min_score == m else ''}' href='{base}min={m}'>{label}</a>"
        for m, label in [(1, "All"), (50, "Score 50+"), (75, "Score 75+")])
    last = store.get_meta("last_check") or "never"
    return f"""<!DOCTYPE html><html><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<meta http-equiv='refresh' content='300'><title>Dilution Watcher</title><style>{CSS}</style></head>
<body><header><div><h1>Dilution Watcher</h1>
<div class='sub'>{len(watch)} tickers · last check {e(last)} · polling every
{cfg.get('poll_minutes', 15)} min</div></div><div class='grow'></div>
<form method='post' action='/check' onsubmit="this.querySelector('button').disabled=true;
this.querySelector('button').textContent='Checking…'"><button>Check now</button></form></header>
<main><div class='cards'>{''.join(cards)}</div>
<h2>{'Flagged filings: ' + e(ticker) if ticker else 'Flagged filings'}
{"<a href='/'>show all</a>" if ticker else ''}<span class='filters'>{filters}</span></h2>
{table}
<p class='note'>Card score = highest filing score in the last 90 days. <b>AI</b> scores come from ASI:One reading
the filing; <b>rules</b> scores are keyword matches only. Not investment advice: open the filing to confirm.</p>
</main></body></html>"""


def serve(store: Store, cfg: dict, run_check, port: int = 8765) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="text/html; charset=utf-8"):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            ticker = (q.get("ticker", [""])[0].upper() or None)
            try:
                min_score = int(q.get("min", ["1"])[0])
            except ValueError:
                min_score = 1
            if u.path == "/":
                self._send(200, render(store, cfg, ticker, min_score))
            elif u.path == "/api/flagged":
                self._send(200, json.dumps(store.flagged(ticker, min_score)),
                           "application/json")
            else:
                self._send(404, "not found", "text/plain")

        def do_POST(self):
            if urlparse(self.path).path == "/check":
                run_check()  # runs synchronously so the page shows fresh results
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()
            else:
                self._send(404, "not found", "text/plain")

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd
