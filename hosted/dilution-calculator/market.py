"""Live market data: stock quotes and news headlines.

This is our integration of the AlphaScout Live Feeds skill by @clai74, bought on the hackathon
marketplace: real-time US quotes from CNBC with a Yahoo Finance fallback, and Google News RSS
headlines, with no API keys. The seller's source link was private when we integrated it, so this
module calls the same public feeds directly behind the two functions the rest of the code uses.

Market data is context only. It never changes the dilution score, which comes from SEC filings
alone so it stays the same for the same filings.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Optional

_UA = "Mozilla/5.0 (compatible; DilutionWatchdog/1.0)"
_cache: dict = {}  # (kind, key) -> (time, value); short-lived, so prices stay fresh


def _get(url: str, timeout: int = 10) -> Optional[bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception:
        return None


def _cached(kind: str, key: str, ttl: int, fetch):
    hit = _cache.get((kind, key))
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fetch()
    if val is not None:
        _cache[(kind, key)] = (time.time(), val)
    return val


def _num(s) -> Optional[float]:
    try:
        return float(str(s).replace(",", "").replace("%", "").replace("+", ""))
    except (TypeError, ValueError):
        return None


def _cnbc(ticker: str) -> Optional[dict]:
    url = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols="
           + urllib.parse.quote(ticker) + "&requestMethod=itv&noform=1&partnerId=2&fund=1"
           "&exthrs=1&output=json&events=1")
    raw = _get(url)
    if not raw:
        return None
    try:
        q = json.loads(raw)["FormattedQuoteResult"]["FormattedQuote"][0]
    except (KeyError, IndexError, ValueError):
        return None
    price = _num(q.get("last"))
    if not price or q.get("code") not in (0, "0", None):
        return None
    return {"price": price, "change_pct": _num(q.get("change_pct")),
            "market_cap": q.get("mktcapView"), "exchange": q.get("exchange"),
            "as_of": q.get("last_time") or q.get("last_timedate"), "source": "CNBC"}


def _yahoo(ticker: str) -> Optional[dict]:
    raw = _get("https://query1.finance.yahoo.com/v8/finance/chart/"
               + urllib.parse.quote(ticker) + "?range=1d&interval=1d")
    try:
        m = json.loads(raw)["chart"]["result"][0]["meta"]
    except (TypeError, KeyError, IndexError, ValueError):
        return None
    price, prev = m.get("regularMarketPrice"), m.get("chartPreviousClose")
    if not price:
        return None
    return {"price": float(price),
            "change_pct": round(100 * (price - prev) / prev, 2) if prev else None,
            "market_cap": None, "exchange": m.get("exchangeName"),
            "as_of": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(m.get("regularMarketTime", 0))),
            "source": "Yahoo Finance"}


def quote(ticker: str) -> Optional[dict]:
    """Latest price for a US stock: {price, change_pct, market_cap, exchange, as_of, source}."""
    t = ticker.upper().strip()
    return _cached("quote", t, 120, lambda: _cnbc(t) or _yahoo(t))


_SUFFIX = re.compile(r"[,.]?\s+(inc|corp|corporation|co|ltd|plc|holdings?|group|n\.?v|s\.?a)\b\.?.*$",
                     re.I)


def news(ticker: str, company: str = "", limit: int = 3) -> list[dict]:
    """Recent headlines about the company from Google News RSS: [{title, source, published, url}]."""
    t = ticker.upper().strip()
    name = _SUFFIX.sub("", company or "").strip(" ,.")
    q = f'"{name}" OR "{t} stock"' if name else f'"{t} stock"'

    def fetch():
        raw = _get("https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": q + " when:30d", "hl": "en-US", "gl": "US", "ceid": "US:en"}))
        if not raw:
            return None
        try:
            items = ET.fromstring(raw).findall("./channel/item")
        except ET.ParseError:
            return None
        out = []
        for it in items[: limit * 3]:
            title = (it.findtext("title") or "").strip()
            src = (it.findtext("source") or "").strip()
            if src and title.endswith(" - " + src):
                title = title[: -len(src) - 3]
            try:
                pub = parsedate_to_datetime(it.findtext("pubDate") or "").date().isoformat()
            except (TypeError, ValueError):
                pub = None
            out.append({"title": title, "source": src, "published": pub,
                        "url": (it.findtext("link") or "").strip()})
        out.sort(key=lambda n: n["published"] or "", reverse=True)  # newest first
        return out[:limit]

    return _cached("news", t, 900, fetch) or []
