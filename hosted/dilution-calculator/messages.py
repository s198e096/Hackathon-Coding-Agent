"""Messages the three agents exchange with each other (uAgents models)."""
from typing import Optional

from uagents import Model


class ProfileRequest(Model):
    """Risk Analyst -> Dilution Calculator: compute a ticker's dilution profile."""
    request_id: str
    ticker: str


class ProfileResponse(Model):
    """Dilution Calculator -> Risk Analyst."""
    request_id: str
    ticker: str
    profile_json: str = ""
    error: Optional[str] = None


class FilingAlert(Model):
    """Filing Watcher -> Risk Analyst: a new dilution filing on the watchlist."""
    ticker: str
    company: str
    form: str
    filed: str
    url: str
    score: int
    headline: str
    facts: str = ""


class WatchRequest(Model):
    """Risk Analyst -> Filing Watcher: change or read the watchlist."""
    action: str  # "add" | "remove" | "list"
    tickers: list[str] = []


class WatchResponse(Model):
    watchlist: list[str]
    message: str
