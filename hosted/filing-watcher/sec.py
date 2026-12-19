"""Thin client for SEC EDGAR's free JSON APIs (no API key needed).

SEC fair-access rules: identify yourself in the User-Agent and stay under
10 requests/second. We throttle to ~6/s.
"""
from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

_MIN_INTERVAL = 0.17  # seconds between requests


class SECClient:
    def __init__(self, user_agent: str, cache_dir: Optional[Path] = None):
        if not user_agent or "example.com" in user_agent:
            raise SystemExit(
                "config.json: set 'sec_user_agent' to your name and contact email, "
                "e.g. \"Jane Doe jane@company.com\" (SEC requires this)."
            )
        self.ua = user_agent
        self.cache_dir = cache_dir  # None: no disk cache (Agentverse-hosted agents)
        if cache_dir is not None:
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                self.cache_dir = None
        self._last = 0.0
        self._tickers = None
        self._tickers_at = 0.0

    # ------------------------------------------------------------------ http
    def _get(self, url: str, max_bytes: Optional[int] = None) -> Optional[bytes]:
        for attempt in range(4):
            wait = _MIN_INTERVAL - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            req = urllib.request.Request(url, headers={"User-Agent": self.ua})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.read(max_bytes) if max_bytes else r.read()
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                    time.sleep(2 ** attempt * 2)
                    continue
                raise
            except urllib.error.URLError:
                if attempt < 3:
                    time.sleep(2 ** attempt * 2)
                    continue
                raise
        return None

    def _json(self, url: str) -> Optional[dict]:
        data = self._get(url)
        return json.loads(data) if data else None

    # ------------------------------------------------------------- endpoints
    def ticker_map(self) -> dict:
        """{TICKER: (cik_int, company_name)} — cached for 24h."""
        if self._tickers is not None and time.time() - self._tickers_at < 86400:
            return self._tickers
        cache = self.cache_dir / "company_tickers.json" if self.cache_dir else None
        if cache and cache.exists() and time.time() - cache.stat().st_mtime < 86400:
            raw = json.loads(cache.read_text())
        else:
            raw = self._json("https://www.sec.gov/files/company_tickers.json") or {}
            if cache:
                try:
                    cache.write_text(json.dumps(raw))
                except OSError:
                    pass
        self._tickers = {v["ticker"].upper(): (int(v["cik_str"]), v["title"]) for v in raw.values()}
        self._tickers_at = time.time()
        return self._tickers

    def recent_filings(self, cik: int) -> list[dict]:
        """Most recent ~1000 filings for a company, newest first."""
        j = self._json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
        if not j:
            return []
        r = j["filings"]["recent"]
        keys = ["accessionNumber", "filingDate", "acceptanceDateTime", "form",
                "items", "primaryDocument", "primaryDocDescription"]
        return [dict(zip(keys, row)) for row in zip(*(r.get(k, []) for k in keys))]

    def shares_outstanding(self, cik: int) -> list[dict]:
        """Cover-page shares outstanding history from XBRL: [{end, val, accn, form}]."""
        j = self._json(
            f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}"
            "/dei/EntityCommonStockSharesOutstanding.json"
        )
        if not j:
            return []
        rows = j.get("units", {}).get("shares", [])
        # Multi-class companies report one row per class: sum by filing+date.
        agg: dict = {}
        for f in rows:
            key = (f["accn"], f["end"])
            if key not in agg:
                agg[key] = {"end": f["end"], "val": 0, "accn": f["accn"],
                            "form": f.get("form", ""), "filed": f.get("filed", "")}
            agg[key]["val"] += int(f["val"])
        by_end: dict = {}
        for row in agg.values():  # if several filings share a date, keep the latest-filed
            if row["end"] not in by_end or row["filed"] > by_end[row["end"]]["filed"]:
                by_end[row["end"]] = row
        return sorted(by_end.values(), key=lambda x: x["end"])

    @staticmethod
    def doc_url(cik: int, accession: str, primary_doc: str) -> str:
        return (f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                f"{accession.replace('-', '')}/{primary_doc}")

    @staticmethod
    def index_url(cik: int, accession: str) -> str:
        return (f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                f"{accession.replace('-', '')}/{accession}-index.htm")

    def exhibit_urls(self, cik: int, accession: str, pattern: str = r"ex-?99") -> list[str]:
        """URLs of a filing's exhibits whose file name matches pattern (e.g. press releases)."""
        j = self._json(f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                       f"{accession.replace('-', '')}/index.json")
        if not j:
            return []
        rx = re.compile(pattern, re.I)
        names = [i["name"] for i in j.get("directory", {}).get("item", [])
                 if rx.search(i["name"]) and i["name"].lower().endswith((".htm", ".html", ".txt"))]
        return [self.doc_url(cik, accession, n) for n in sorted(names)]

    def doc_text(self, url: str, max_bytes: int = 2_500_000, lower: bool = True) -> str:
        """Fetch a filing document and return plain text (lowercased by default)."""
        data = self._get(url, max_bytes=max_bytes)
        if not data:
            return ""
        t = data.decode("utf-8", errors="ignore")
        t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t)
        t = re.sub(r"(?s)<[^>]+>", " ", t)
        t = html.unescape(t).replace("\u00a0", " ")
        t = re.sub(r"[\u2010-\u2015]", "-", t)  # normalise fancy dashes
        t = re.sub(r"[\u2018\u2019]", "'", t)
        t = re.sub(r"\s+", " ", t)
        return t.lower() if lower else t
