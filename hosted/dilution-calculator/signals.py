"""Rules that turn an SEC filing into a dilution-risk score (0-99) plus reasons."""
from __future__ import annotations

import re
from typing import Optional

# form type -> (base score, explanation, fetch document text?)
FORM_RULES: dict = {
    # Offerings actually happening
    "424B5": (80, "Prospectus supplement: shares being sold off a shelf", True),
    "424B4": (80, "Final prospectus: priced public offering", True),
    "424B1": (75, "Final prospectus: offering", True),
    "424B3": (45, "Prospectus (often a resale by selling holders)", True),
    "424B7": (45, "Prospectus supplement (resale)", True),
    "424B2": (30, "Prospectus supplement (often debt notes)", True),
    "EFFECT": (65, "SEC declared a registration statement effective", False),
    # Registrations: the company is getting ready to sell
    "S-1": (65, "New registration statement (S-1)", True),
    "S-1/A": (55, "Amended S-1: offering getting closer", True),
    "F-1": (65, "New registration statement (F-1)", True),
    "F-1/A": (55, "Amended F-1: offering getting closer", True),
    "S-3": (60, "Shelf registration (S-3): can sell shares at any time once effective", True),
    "S-3/A": (55, "Amended shelf registration (S-3/A)", True),
    "F-3": (60, "Shelf registration (F-3)", True),
    "F-3/A": (55, "Amended shelf registration (F-3/A)", True),
    "S-3ASR": (50, "Automatic shelf registration (S-3ASR)", True),
    "F-3ASR": (50, "Automatic shelf registration (F-3ASR)", True),
    "S-8": (20, "Employee stock plan registration (S-8)", False),
    "D": (40, "Form D: unregistered private placement", False),
    "D/A": (30, "Form D/A: private placement amendment", False),
    # Need the text to decide
    "8-K": (0, None, True),
    "8-K/A": (0, None, True),
    "6-K": (0, None, True),
    "PRE 14A": (0, None, True),
    "DEF 14A": (0, None, True),
    "PRE 14C": (0, None, True),
    "DEF 14C": (0, None, True),
}

ITEM_RULES: dict = {
    "3.02": (70, "8-K Item 3.02: unregistered sale of equity securities"),
    "3.03": (40, "8-K Item 3.03: material modification of shareholder rights"),
    "3.01": (35, "8-K Item 3.01: exchange listing deficiency (pressure to raise cash)"),
    "5.03": (20, "8-K Item 5.03: charter or bylaw amendment"),
}

KEYWORD_RULES: list = [
    (r"at[- ]the[- ]market (offering|issuance|sales?|program|facility|equity)"
     r"|equity distribution agreement|open market sale agreement|\bsales agreement\b",
     75, "At-the-market (ATM) program"),
    (r"registered direct offering", 85, "Registered direct offering"),
    (r"underwritten (public )?offering|underwriting agreement", 75, "Underwritten offering"),
    (r"securities purchase agreement", 65, "Securities purchase agreement"),
    (r"private placement", 55, "Private placement"),
    (r"pre-funded warrants?", 70, "Pre-funded warrants (typical of small-cap raises)"),
    (r"warrant inducement|inducement letter", 70, "Warrant inducement deal"),
    (r"convertible (senior )?(promissory )?(notes?|debentures?)|convertible preferred",
     55, "Convertible securities"),
    (r"equity line of credit|committed equity facility|standby equity purchase agreement"
     r"|common stock purchase agreement|purchase agreement with lincoln park",
     70, "Equity line (ELOC)"),
    (r"increase[^.]{0,80}authori[sz]ed (number of )?(shares|common|capital)",
     60, "Proposal to increase authorized shares"),
    (r"reverse (stock |share )?split", 50, "Reverse stock split"),
    (r"minimum bid price", 35, "Exchange minimum-bid-price deficiency"),
    (r"substantial doubt[^.]{0,60}going concern", 35, "Going-concern doubt"),
    (r"selling (stock|share)holders?", 40, "Resale by selling shareholders"),
]
_COMPILED = [(re.compile(p), w, label) for p, w, label in KEYWORD_RULES]

# Plain bond deals (e.g. "$7.5B of notes due 2030") use the same offering language
# but don't create new shares. Detect them so they don't trigger alerts.
_DEBT_RX = re.compile(r"aggregate principal amount|notes due \d{4}|debentures due \d{4}"
                      r"|debt securities")
_EQUITY_RX = re.compile(r"shares of (our )?(class [a-c] )?(common|ordinary) (stock|shares)"
                        r"|ordinary shares|american depositary shares|pre-funded"
                        r"|warrants to purchase|convertible|exchangeable")
DEBT_CAP = 15


def is_debt_only(text: str) -> bool:
    # Only the cover/summary says what is actually being sold; the base prospectus
    # further down describes every security type the company *could* issue.
    head = text[:15000]
    return len(_DEBT_RX.findall(head)) >= 3 and not _EQUITY_RX.search(head)


def needs_text(form: str) -> bool:
    rule = FORM_RULES.get(form)
    return bool(rule and rule[2])


def is_relevant(form: str) -> bool:
    return form in FORM_RULES


def score_filing(form: str, items: str, text: Optional[str]) -> tuple[int, list[str]]:
    """Return (score, reasons). A score of 0 means nothing dilution-related was found."""
    hits: list[tuple[int, str]] = []
    base, why, _ = FORM_RULES.get(form, (0, None, False))
    if why:
        hits.append((base, why))
    for item in (items or "").split(","):
        item = item.strip()
        if item in ITEM_RULES:
            hits.append(ITEM_RULES[item])
    if text:
        for rx, w, label in _COMPILED:
            if rx.search(text):
                hits.append((w, label))
    if not hits:
        return 0, []
    hits.sort(key=lambda h: -h[0])
    score = min(99, hits[0][0] + 5 * (len(hits) - 1))
    reasons = [label for _, label in hits]
    if text and is_debt_only(text) and not any(i.strip() == "3.02" for i in (items or "").split(",")):
        return min(score, DEBT_CAP), ["Debt offering (notes, no shares): likely non-dilutive"] + reasons
    return score, reasons


def share_change(history: list[dict]) -> dict:
    """Summarise share-count growth from a sorted shares-outstanding history."""
    out = {"latest": None, "prev_pct": None, "yoy_pct": None, "latest_end": None,
           "latest_accn": None, "latest_filed": None}
    if not history:
        return out
    latest = history[-1]
    out.update(latest=latest["val"], latest_end=latest["end"], latest_accn=latest["accn"],
               latest_filed=latest.get("filed"))
    if len(history) >= 2 and history[-2]["val"]:
        out["prev_pct"] = round(100 * (latest["val"] / history[-2]["val"] - 1), 1)
    # closest data point to one year before the latest one (within ±75 days)
    from datetime import date
    le = date.fromisoformat(latest["end"])
    best = None
    for h in history[:-1]:
        days = (le - date.fromisoformat(h["end"])).days
        if 290 <= days <= 440 and (best is None or abs(days - 365) < abs(best[0] - 365)):
            best = (days, h)
    if best and best[1]["val"]:
        out["yoy_pct"] = round(100 * (latest["val"] / best[1]["val"] - 1), 1)
    return out
