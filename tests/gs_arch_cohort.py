#!/usr/bin/env python3
# cql-regression: gs-arch-cohort H1
"""fixture: gs-arch-cohort — cohort measurement must report honestly and never promote.

Mandate s10-s13: accepted vs rejected vs benchmark, false-acceptance/false-rejection, forecast bias
(mean AND median, both signs), UNKNOWN share, class-level keys only.

Teeth: case 3 asserts that a cohort with a ONE-WAY outcome (all winners) can never reach
POLICY_EVIDENCE — remove the mixed-win/loss blocker and this fixture fails.

Isolated GS_ARCH_DIR; the real store is never touched.
Run: python tests/gs_arch_cohort.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch import ArchStore, CohortRecord
from gs_arch.cohort import compute, key_of

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def rec(store: ArchStore, cid: str, cand: str, decision: str, *, cls="HK_EQUITY_LARGE",
        alpha=None, classification=None) -> None:
    fo = None
    if alpha is not None:
        fo = {"alpha": alpha, "benchmark": "HK.02800", "window": "2026-09-21..2026-10-19",
              "classification": classification or ("EXECUTION_DEVIATION" if alpha < 0 else "NO_ERROR"),
              "source": "futu_history_kline"}
    store.append("cohort", CohortRecord(
        cohort_id=cid, candidate_id=cand, decision_time="2026-09-20T12:00:00+09:00",
        decision=decision, factor_profile=["REGULATION"], evidence_class="SUPPORTING",
        candidate_class=cls, policy_version="futu_sim_policy v1",
        regime_context="normal", benchmark_context="HK.02800",
        rejection_reason="policy bar not met" if decision == "REJECT" else "",
        future_outcome=fo))


def only(store: ArchStore) -> dict:
    """The single cohort on this store, asserting the key shape of a legacy (pre-horizon) record."""
    res = compute(store)
    check(len(res["cohorts"]) == 1, f"expected exactly one cohort, got {list(res['cohorts'])}")
    k = next(iter(res["cohorts"]))
    check(k.endswith("|UNKNOWN|UNKNOWN"),
          f"a legacy record must read UNKNOWN for strategy_class/horizon, got key {k}")
    return res["cohorts"][k]


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="gs_arch_cohort_"))
    store = ArchStore(tmp / "arch")

    # --- case 1: three measurable, mixed win/loss, all class-level keys -------------------------
    rec(store, "CH-1", "HK.00688", "TRADE", alpha=2.0, classification="NO_ERROR")
    rec(store, "CH-2", "HK.00392", "REJECT", alpha=-1.0)
    rec(store, "CH-3", "HK.00914", "WATCH", alpha=3.0, classification="NO_ERROR")
    m1 = only(store)
    check(m1["n"] == 3, f"case1 n={m1['n']}")
    check(m1["measurable"] == 3, f"case1 measurable={m1['measurable']}")
    check(m1["unknown_share"] == 0.0, f"case1 unknown_share={m1['unknown_share']}")
    check(m1["forecast_bias"]["mean_alpha"] == 1.333, f"case1 mean={m1['forecast_bias']['mean_alpha']}")
    check(m1["forecast_bias"]["median_alpha"] == 2.0, f"case1 median={m1['forecast_bias']['median_alpha']}")
    check(m1["forecast_bias"]["positive"] == 2 and m1["forecast_bias"]["negative"] == 1,
          f"case1 signs {m1['forecast_bias']}")
    check(m1["false_acceptance"] == 0, f"case1 false_accept={m1['false_acceptance']}")
    check(m1["false_rejection"] == 1, f"case1 false_reject={m1['false_rejection']}")
    check(m1["accepted"]["mean_alpha"] == 2.0, f"case1 accepted={m1['accepted']}")
    check(m1["rejected"]["mean_alpha"] == 1.0, f"case1 rejected={m1['rejected']}")
    check(m1["learning_level"] == "POLICY_EVIDENCE", f"case1 level={m1['learning_level']}")
    check(m1["eligibility"]["eligible_for_policy_evidence"], "case1 should be eligible")

    # --- case 2: a single outcome is NOT a lesson [s11 / INV-03] -------------------------------
    store2 = ArchStore(tmp / "arch2")
    rec(store2, "CH-4", "HK.00012", "TRADE", alpha=-5.0)
    m2 = only(store2)
    check(m2["learning_level"] == "OBSERVATION", f"case2 level={m2['learning_level']} (n=1)")
    check(not m2["eligibility"]["eligible_for_policy_evidence"], "case2 must not be eligible")

    # --- case 3 (TEETH): three outcomes, all winners -> PATTERN at most, never POLICY_EVIDENCE --
    store3 = ArchStore(tmp / "arch3")
    rec(store3, "CH-5", "HK.00700", "TRADE", alpha=1.0, classification="NO_ERROR")
    rec(store3, "CH-6", "HK.00005", "TRADE", alpha=2.0, classification="NO_ERROR")
    rec(store3, "CH-7", "HK.00762", "TRADE", alpha=3.0, classification="NO_ERROR")
    m3 = only(store3)
    check(m3["n"] == 3, f"case3 n={m3['n']}")
    check(not m3["eligibility"]["eligible_for_policy_evidence"],
          "case3: a one-way cohort must NOT be eligible (no losing arm)")
    check(any("mixed win/loss" in b for b in m3["eligibility"]["blockers"]),
          f"case3 blockers did not name the win/loss mix: {m3['eligibility']['blockers']}")
    check(m3["learning_level"] == "PATTERN", f"case3 level={m3['learning_level']} must be PATTERN")
    check(m3["false_rejection"] == 0, "case3 has no rejected candidates")

    # --- case 4: unmeasurable records are counted, never imputed --------------------------------
    store4 = ArchStore(tmp / "arch4")
    rec(store4, "CH-8", "HK.00688", "REJECT", alpha=None)
    rec(store4, "CH-9", "HK.00392", "TRADE", alpha=None)
    m4 = only(store4)
    check(m4["measurable"] == 0, f"case4 measurable={m4['measurable']}")
    check(m4["unknown_share"] == 1.0, f"case4 unknown_share={m4['unknown_share']}")
    check(m4["forecast_bias"]["mean_alpha"] is None, "case4 must not impute a mean from nothing")
    check(m4["learning_level"] == "OBSERVATION", f"case4 level={m4['learning_level']}")

    # --- case 5: a ticker-scoped key is refused, not grouped [s12] ------------------------------
    store5 = ArchStore(tmp / "arch5")
    rec(store5, "CH-10", "US.NVDA", "TRADE", cls="US.NVDA", alpha=1.0)
    res5 = compute(store5)
    check("TICKER_SCOPED_REFUSED" in res5["cohorts"], f"case5 groups: {list(res5['cohorts'])}")
    check(res5["summary"]["ticker_scoped_refused"] == 1, "case5 summary did not count the refusal")
    check(key_of({"policy_version": "v", "candidate_class": "US.NVDA"}) == ("TICKER_SCOPED_REFUSED",),
          "case5 key_of did not refuse a ticker key")

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-arch-cohort: OK — mixed cohort measured (mean/median/signs, false-accept 0, "
          "false-reject 1); n=1 -> OBSERVATION; one-way cohort -> PATTERN (not eligible); "
          "unmeasurable never imputed; ticker keys refused.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
