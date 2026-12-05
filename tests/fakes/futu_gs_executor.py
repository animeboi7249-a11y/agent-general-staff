"""Reference shim for the execution gate used by `tests/gs_auto_execute_failclosed.py`.

This is NOT the deployed executor. The deployment's executor is coupled to a specific broker and
account material and is deliberately not published; this shim implements only the documented gate
so the safety rules can be exercised by a fixture:

  * only `decision_type == "TRADE"` may ever be executable
  * a TRADE needs `trade_authorised: true` and a strategy class (the "book")
  * the authorisation is DAILY: a decision decided on another date is stale
  * an already-held name is never re-admitted (no averaging up)
  * exposure headroom binds: a new entry that would push a book past its cap is refused

If you plug in your own executor, keep this same surface (`executable`, `plan`, `book_equity`) so the
fixture keeps its teeth.
"""
from __future__ import annotations

from datetime import date, datetime

# policy s8: market equity splits 50/50 across the two books; s3 caps a book at 60% exposure
BOOK_SPLIT = {"LONG_TERM": 0.5, "SHORT_TERM": 0.5}
EXPOSURE_CAP = 0.60
ENTRY_SIZE = 0.10          # share of a book's equity committed per new entry


def _day_of(value: str) -> str:
    """ISO datetime -> date string; a bare date passes through."""
    try:
        return datetime.fromisoformat(value).date().isoformat()
    except ValueError:
        return date.fromisoformat(value[:10]).isoformat()


def executable(decision: dict, day: str) -> tuple[bool, str]:
    """Can this decision be sent to the broker on `day`?"""
    if decision.get("decision_type") != "TRADE":
        return False, "not a TRADE decision"
    if not decision.get("trade_authorised"):
        return False, "no trade authorisation"
    if not decision.get("strategy_class"):
        return False, "decision names no book"
    decided = decision.get("decided_at", "")
    if not decided or _day_of(decided) != _day_of(day):
        return False, "authorisation is not for this day"
    return True, "authorised"


def book_equity(equity: float) -> dict:
    return {book: equity * share for book, share in BOOK_SPLIT.items()}


def plan(decisions, equity: float, held, exposure: dict, day: str) -> list[dict]:
    """Return the rows that WOULD be sent. Invalid decisions produce no row."""
    books = book_equity(equity)
    rows = []
    for d in decisions:
        ok, reason = executable(d, day)
        if not ok:
            continue
        name = d.get("candidate")
        if name in set(held or []):
            continue
        book = d.get("strategy_class")
        cap = EXPOSURE_CAP * books.get(book, 0.0)
        used = float((exposure or {}).get(book, 0.0))
        if used + ENTRY_SIZE * books.get(book, 0.0) > cap:
            continue
        rows.append({"decision": d, "book": book, "reason": reason})
    return rows
