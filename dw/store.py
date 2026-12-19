"""SQLite persistence: every reviewed filing, share-count snapshots, and alert state."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS filings (
    accession   TEXT PRIMARY KEY,
    ticker      TEXT NOT NULL,
    cik         INTEGER NOT NULL,
    company     TEXT,
    form        TEXT NOT NULL,
    filed       TEXT NOT NULL,
    accepted    TEXT,
    url         TEXT,
    index_url   TEXT,
    description TEXT,
    score       INTEGER NOT NULL,
    reasons     TEXT NOT NULL,
    alerted     INTEGER NOT NULL DEFAULT 0,
    seen_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_filings_ticker ON filings(ticker, filed);
CREATE TABLE IF NOT EXISTS shares (
    ticker   TEXT PRIMARY KEY,
    company  TEXT,
    latest   INTEGER,
    latest_end TEXT,
    latest_accn TEXT,
    prev_pct REAL,
    yoy_pct  REAL,
    alerted_accn TEXT,
    updated  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


def _row(r) -> dict:
    d = dict(r)
    d["reasons"] = json.loads(d["reasons"])
    d["ai"] = json.loads(d["ai_json"]) if d.get("ai_json") else None
    d["eff_score"] = d["ai_score"] if d.get("ai_score") is not None else d["score"]
    return d


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)
            cols = {r["name"] for r in self.db.execute("PRAGMA table_info(filings)")}
            for col, typ in [("ai_score", "INTEGER"), ("ai_json", "TEXT"), ("ai_cost", "REAL")]:
                if col not in cols:
                    self.db.execute(f"ALTER TABLE filings ADD COLUMN {col} {typ}")
            self.db.commit()

    def set_ai(self, accession: str, analysis: dict, cost: float) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE filings SET ai_score=?, ai_json=?, ai_cost=? WHERE accession=?",
                            (analysis["risk_score"], json.dumps(analysis), cost, accession))

    def ai_spend(self, since: str) -> float:
        with self.lock:
            r = self.db.execute("SELECT COALESCE(SUM(ai_cost),0) s FROM filings WHERE seen_at>=?",
                                (since,)).fetchone()
        return r["s"]

    def known(self, accession: str) -> bool:
        with self.lock:
            return self.db.execute("SELECT 1 FROM filings WHERE accession=?",
                                   (accession,)).fetchone() is not None

    def add_filing(self, row: dict) -> None:
        with self.lock, self.db:
            self.db.execute(
                """INSERT OR IGNORE INTO filings
                   (accession,ticker,cik,company,form,filed,accepted,url,index_url,
                    description,score,reasons,alerted)
                   VALUES (:accession,:ticker,:cik,:company,:form,:filed,:accepted,:url,
                           :index_url,:description,:score,:reasons,:alerted)""",
                {**row, "reasons": json.dumps(row["reasons"])})

    def pending_alerts(self, min_score: int, since: str) -> list[dict]:
        """Flagged filings not yet emailed (retried until an email succeeds)."""
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM filings WHERE alerted=0 AND COALESCE(ai_score,score)>=? "
                "AND filed>=? ORDER BY COALESCE(ai_score,score) DESC", (min_score, since)).fetchall()
        return [_row(r) for r in rows]

    def needs_ai(self, min_score: int, since: str) -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM filings WHERE ai_score IS NULL AND score>=? AND filed>=? "
                "AND alerted=0 ORDER BY filed DESC", (min_score, since)).fetchall()
        return [_row(r) for r in rows]

    def mark_alerted(self, accessions: list[str]) -> None:
        with self.lock, self.db:
            self.db.executemany("UPDATE filings SET alerted=1 WHERE accession=?",
                                [(a,) for a in accessions])

    def upsert_shares(self, ticker: str, company: str, s: dict) -> None:
        with self.lock, self.db:
            self.db.execute(
                """INSERT INTO shares (ticker,company,latest,latest_end,latest_accn,prev_pct,yoy_pct)
                   VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(ticker) DO UPDATE SET company=excluded.company,
                     latest=excluded.latest, latest_end=excluded.latest_end,
                     latest_accn=excluded.latest_accn, prev_pct=excluded.prev_pct,
                     yoy_pct=excluded.yoy_pct, updated=datetime('now')""",
                (ticker, company, s["latest"], s["latest_end"], s["latest_accn"],
                 s["prev_pct"], s["yoy_pct"]))

    def shares_alerted_accn(self, ticker: str):
        with self.lock:
            r = self.db.execute("SELECT alerted_accn FROM shares WHERE ticker=?",
                                (ticker,)).fetchone()
        return r["alerted_accn"] if r else None

    def set_shares_alerted(self, ticker: str, accn: str) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE shares SET alerted_accn=? WHERE ticker=?", (accn, ticker))

    def flagged(self, ticker: str = None, min_score: int = 1, limit: int = 500) -> list[dict]:
        q = "SELECT * FROM filings WHERE (score>0 OR ai_score>0) AND COALESCE(ai_score,score)>=?"
        args: list = [min_score]
        if ticker:
            q += " AND ticker=?"
            args.append(ticker)
        q += " ORDER BY filed DESC, accepted DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            rows = self.db.execute(q, args).fetchall()
        return [_row(r) for r in rows]

    def shares_all(self) -> dict:
        with self.lock:
            return {r["ticker"]: dict(r) for r in self.db.execute("SELECT * FROM shares")}

    def get_meta(self, k: str):
        with self.lock:
            r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r["v"] if r else None

    def set_meta(self, k: str, v: str) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO meta (k,v) VALUES (?,?)", (k, v))
