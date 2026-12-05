#!/usr/bin/env python3
# cql-regression: gs-order-budget H1
"""fixture: gs-order-budget — PC-11 design A: exits uncapped, entries evidence-driven.

The old policy line "<= 3 orders/market/day" was prose only (no script enforced it, verified by search).
This fixture pins the replacement's behaviour, especially the part a crisis depends on: a full book at
maximum exposure must STILL be able to sell.

Asserts:
  * a risk-reducing order is allowed even at 12/12 positions AND 60% exposure AND 0 allowance  <- teeth;
  * the entry allowance equals the number of gate-passing, unheld candidates                   <- teeth;
  * the allowance is still capped by position slots and by deployable exposure (rails dominate);
  * zero passing candidates -> zero entries allowed (today's real state: 16/16 blocked);
  * no fixed daily number exists anywhere in the decision (the binding constraint is named).

Run: python tests/gs_order_budget.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch.order_budget import (
    MAX_EXPOSURE,
    MAX_POSITIONS,
    UNIT_POSITION_PCT,
    authorise,
    entry_allowance,
    is_risk_reducing,
)

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def main() -> int:
    # 1. today's real state: nothing passed the evidence gate -> nothing may be entered
    z = entry_allowance([], [], equity=964_009, exposure_value=0.0)
    check(z["allowance"] == 0, f"no evidence must mean no entries, got {z['allowance']}")
    check(authorise("BUY", "US", entry_allowance_result=z)["allowed"] is False,
          "a BUY with no allowance must be refused")
    check(authorise("BUY", "US")["reason"] == "NO_EVIDENCE_ALLOWANCE",
          "a BUY without a computed allowance must be refused, not assumed")

    # 2. evidence drives the number (HK book: 500k, empty)
    a = entry_allowance(["HK.00688", "HK.00392", "HK.00914", "HK.00700", "HK.00005"], [],
                        equity=500_000.0, exposure_value=0.0)
    check(a["allowance"] == 5, f"5 passing candidates should allow 5 entries, got {a['allowance']}")
    check(a["binding_constraint"] == "EVIDENCE", f"binding={a['binding_constraint']}")
    check(a["slots_left"] == MAX_POSITIONS and a["unit_position"] == 500_000 * UNIT_POSITION_PCT,
          f"slots/unit wrong: {a}")

    # 3. the rails still dominate: 8 passing but exposure nearly full (US book: 964,009 @ 52%)
    b = entry_allowance([f"US.{i:05d}" for i in range(8)], [], equity=964_009.0, exposure_value=500_000.0)
    check(b["allowance"] == 1, f"capital must cap the allowance at 1, got {b}")
    check(b["binding_constraint"] == "DEPLOYABLE_EXPOSURE", f"binding={b['binding_constraint']}")

    # 3b. exposure at the 60% ceiling -> no entry at all, however good the evidence
    c = entry_allowance([f"US.{i:05d}" for i in range(20)], [], equity=964_009.0,
                        exposure_value=964_009.0 * MAX_EXPOSURE)
    check(c["allowance"] == 0, f"at the exposure ceiling the allowance must be 0, got {c['allowance']}")

    # 3c. position slots bind
    held12 = [f"HK.{i:05d}" for i in range(12)]
    d = entry_allowance(["HK.09999"], held12, equity=500_000.0, exposure_value=0.0)
    check(d["allowance"] == 0 and d["binding_constraint"] == "POSITION_SLOTS",
          f"12/12 positions must bind, got {d}")

    # 4. an already-held name is not a new entry (no doubling up)
    e = entry_allowance(["HK.00688"], ["HK.00688"], equity=500_000.0, exposure_value=0.0)
    check(e["allowance"] == 0 and e["already_held_excluded"] == ["HK.00688"],
          f"a held name must not consume an entry, got {e}")

    # 5. TEETH: the crisis case — full book, max exposure, no allowance, must still be able to SELL
    crisis = entry_allowance(["US.00001"], held12, equity=100_000.0,
                             exposure_value=100_000.0 * MAX_EXPOSURE)
    check(crisis["allowance"] == 0, "the crisis case must have no entry allowance")
    for action in ("SELL", "STOP_LOSS", "THESIS_EXIT", "REDUCE", "LIQUIDATION"):
        r = authorise(action, "US", entry_allowance_result=crisis, entries_used=99)
        check(r["allowed"] is True, f"{action} must never be blocked (got {r})")
        check(r["reason"] == "RISK_REDUCING_UNCAPPED", f"{action} reason={r['reason']}")
    check(all(is_risk_reducing(a) for a in ("SELL", "STOP_LOSS", "THESIS_EXIT", "REDUCE", "LIQUIDATION")),
          "the risk-reducing set must cover every exit route")
    check(not is_risk_reducing("BUY"), "BUY must not be treated as risk-reducing")

    # 6. entries stop exactly at the allowance
    p = entry_allowance(["HK.00001", "HK.00002"], [], equity=500_000.0, exposure_value=0.0)
    check(authorise("BUY", "HK", code="HK.00001", entry_allowance_result=p, entries_used=0)["allowed"],
          "the first entry must pass")
    check(authorise("BUY", "HK", code="HK.00002", entry_allowance_result=p, entries_used=2)["allowed"] is False,
          "entries beyond the allowance must be refused")
    check(authorise("BUY", "HK", entry_allowance_result=p, entries_used=99)["reason"] == "ALLOWANCE_EXHAUSTED",
          "the refusal reason must name the exhausted allowance")

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-order-budget: OK — exits are never capped (a full book at 60% exposure can still sell); "
          "entries follow the evidence gate and are bound by the existing rails; today's state (0 "
          "passing candidates) allows 0 entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
