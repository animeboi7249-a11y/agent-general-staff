"""Order budget — PC-11 design A (Commander 2026-09-20).

Replaces the old "<= 3 orders/market/day" line, which was **never enforced by any code** (verified by
searching scripts/ — the cap existed only in the policy prose). A rule that no script runs does not
exist, so this module is the first actual enforcement.

Commander's rule:
  * exits / reductions are NEVER counted and NEVER blocked — a crisis must never be unable to sell;
  * entries are driven by EVIDENCE: the allowance is the number of candidates that passed the evidence
    gate and the policy gate and are not already held — with no invented constant;
  * the existing risk rails still bind (they are the real brake), so the allowance is also capped by
    remaining position slots and remaining deployable exposure. Zero new thresholds.

Nothing here invents a number: 12, 6% and 60% are policy §3 / §3A values already in force.
"""
from __future__ import annotations

MAX_POSITIONS = 12          # policy §3: positions 5-12, hard ceiling 12
UNIT_POSITION_PCT = 0.06    # policy §3A: unit position = equity x 6%
MAX_EXPOSURE = 0.60         # policy §3: total exposure <= 60%

RISK_REDUCING = ("SELL", "STOP_LOSS", "THESIS_EXIT", "REDUCE", "LIQUIDATION")


def is_risk_reducing(action: str) -> bool:
    return str(action).upper() in RISK_REDUCING


def entry_allowance(passing_candidates, held_codes, equity: float, exposure_value: float) -> dict:
    """How many NEW positions may be opened today, and which constraint decided it."""
    held = {str(c) for c in held_codes}
    eligible = [c for c in passing_candidates if str(c) not in held]
    slots = max(0, MAX_POSITIONS - len(held))
    unit = equity * UNIT_POSITION_PCT
    deployable = max(0.0, equity * MAX_EXPOSURE - exposure_value)
    by_capital = int(deployable // unit) if unit > 0 else 0
    allowance = min(len(eligible), slots, by_capital)

    if allowance == len(eligible):
        binding = "EVIDENCE"          # the gate is the brake — the intended behaviour
    elif allowance == slots:
        binding = "POSITION_SLOTS"
    else:
        binding = "DEPLOYABLE_EXPOSURE"

    return {"allowance": allowance, "binding_constraint": binding,
            "eligible_candidates": eligible, "candidates_seen": len(list(passing_candidates)),
            "already_held_excluded": sorted(held & {str(c) for c in passing_candidates}),
            "slots_left": slots, "unit_position": round(unit, 2),
            "deployable": round(deployable, 2), "by_capital": by_capital,
            "note": "no fixed daily number: entries exist only where evidence exists"}


def authorise(action: str, market: str, code: str | None = None, *, entry_allowance_result: dict | None = None,
              entries_used: int = 0) -> dict:
    """The single gate every order passes. Exits always pass; entries must fit the allowance."""
    if is_risk_reducing(action):
        return {"allowed": True, "reason": "RISK_REDUCING_UNCAPPED",
                "detail": f"{action} reduces or closes exposure — never counted, never blocked "
                          f"(PC-11 design A)"}
    if entry_allowance_result is None:
        return {"allowed": False, "reason": "NO_EVIDENCE_ALLOWANCE",
                "detail": "no entry allowance was computed — refusing rather than assuming one"}
    allowance = int(entry_allowance_result.get("allowance", 0))
    if entries_used >= allowance:
        return {"allowed": False, "reason": "ALLOWANCE_EXHAUSTED",
                "detail": f"{entries_used} entries used of {allowance} "
                          f"(binding: {entry_allowance_result.get('binding_constraint')})"}
    return {"allowed": True, "reason": "WITHIN_EVIDENCE_ALLOWANCE",
            "detail": f"entry {entries_used + 1} of {allowance}"}
