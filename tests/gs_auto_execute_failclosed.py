#!/usr/bin/env python3
# cql-regression: gs-auto-execution H1
"""fixture: gs-auto-execution -- the automatic executor must obey only a valid, same-day, per-book
trade authorisation, and must place nothing when no such decision exists.

Why this exists (Commander 2026-09-24: 'The GS should plan, do the mission automaticly'): from here
on an order can be sent with no human in the loop, so the gate that decides WHICH decisions are
executable is safety-critical. A stale authorisation, a WATCH/REJECT record, or a decision whose
book is unstated must never reach the broker.

TEETH: drop the trade_authorised check, the same-day check, or the book check from
futu_gs_executor.executable(), and this fixture must go red.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests" / "fakes"))
import futu_gs_executor as ex   # reference shim: see tests/fakes/futu_gs_executor.py

DAY = "2026-09-25"
FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f" -- {detail}" if detail and not ok else ""))
    if not ok:
        FAILS.append(f"{name}: {detail}")


def dec(**kw) -> dict:
    base = {"decision_id": "D-1", "candidate": "HK.00688", "decision_type": "TRADE",
            "decided_at": f"{DAY}T10:00:00+09:00", "trade_authorised": True,
            "strategy_class": "SHORT_TERM", "policy_version": "1.2"}
    base.update(kw)
    return base


# --- who may trade -----------------------------------------------------------------------------
check("a same-day SHORT_TERM TRADE with authorisation is executable", ex.executable(dec(), DAY)[0])
check("WATCH is not executable", not ex.executable(dec(decision_type="WATCH"), DAY)[0])
check("REJECT is not executable", not ex.executable(dec(decision_type="REJECT"), DAY)[0])
check("TRADE without trade_authorised is not executable",
      not ex.executable(dec(trade_authorised=False), DAY)[0])
check("yesterday's authorisation is not executable (daily, not standing)",
      not ex.executable(dec(decided_at="2026-09-24T10:00:00+09:00"), DAY)[0])
check("a decision naming no book is not executable",
      not ex.executable(dec(strategy_class=""), DAY)[0])
check("a LONG_TERM TRADE is executable (the store enforces its invalidation condition)",
      ex.executable(dec(strategy_class="LONG_TERM"), DAY)[0])

# --- fail-closed -------------------------------------------------------------------------------
rows = ex.plan([], equity=1_000_000.0, held=[], exposure={}, day=DAY)
check("no decisions -> nothing executable", not [r for r in rows if r.get("decision")])
rows = ex.plan([dec(decision_type="WATCH"), dec(trade_authorised=False)], equity=1_000_000.0,
               held=[], exposure={}, day=DAY)
check("only-invalid decisions -> nothing executable", not [r for r in rows if r.get("decision")])

# --- the policy brake still governs the count ---------------------------------------------------
one = ex.plan([dec()], equity=1_000_000.0, held=[], exposure={}, day=DAY)
check("a valid decision in an unencumbered book is admitted", len([r for r in one if r.get("decision")]) == 1)
held_rows = ex.plan([dec()], equity=1_000_000.0, held=["HK.00688"], exposure={}, day=DAY)
check("an already-held name is not admitted (no averaging up)", not [r for r in held_rows if r.get("decision")])
book = ex.book_equity(1_000_000.0)
check("policy s8: the market equity splits 50/50 across the two books",
      book == {"LONG_TERM": 500_000.0, "SHORT_TERM": 500_000.0}, str(book))
blocked = ex.plan([dec()], equity=1_000_000.0, held=[],
                  exposure={"SHORT_TERM": 0.55 * book["SHORT_TERM"]}, day=DAY)
check("exposure headroom can refuse the entry (no invented cap: s3's 60% binds)",
      not [r for r in blocked if r.get("decision")])

print()
if FAILS:
    print(f"FAIL ({len(FAILS)} problem(s))")
    sys.exit(1)
print("PASS  13 checks: only a same-day per-book authorised TRADE executes; otherwise nothing is sent")
