#!/usr/bin/env python3
# cql-regression: gs-arch-horizons H1
"""fixture: gs-arch-horizons — a long-term result and a short-term result must NEVER be scored together.

Commander direction 2026-09-20: train long-term first, then short-term; eventually short-term for rapid
capital gain and long-term for stable income. Two books means two cohorts, two benchmarks and two
learning streams — if they merge, every number that follows is uninterpretable.

Asserts:
  * two records identical except (strategy_class, horizon) land in TWO cohorts          <- teeth;
  * legacy records without a horizon still validate and group under UNKNOWN (backward compat);
  * learning_speed() arithmetic: breadth buys back the learning speed a long horizon spends;
  * the 18 invariants still hold with the new key fields.

Run: python tests/gs_arch_horizons.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch import ArchStore, CohortRecord, check_all
from gs_arch.cohort import KEY_FIELDS, compute, learning_speed

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def rec(store: ArchStore, cid: str, cand: str, *, strategy: str = "", horizon: str = "") -> None:
    store.append("cohort", CohortRecord(
        cohort_id=cid, candidate_id=cand, decision_time="2026-09-20T23:00:00+09:00",
        decision="TRADE", factor_profile=["FUNDAMENTALS"], evidence_class="SUPPORTING",
        candidate_class="HK_EQUITY_LARGE", policy_version="futu_sim_policy v1",
        regime_context="normal", benchmark_context="HK.02800",
        strategy_class=strategy, horizon=horizon,
        future_outcome={"alpha": 1.0, "benchmark": "HK.02800", "window": "w",
                        "classification": "NO_ERROR", "source": "futu_history_kline"}))


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="gs_arch_horizons_"))
    store = ArchStore(tmp / "arch")

    # ---- the two books must not merge ---------------------------------------------------------
    check("horizon" in KEY_FIELDS and "strategy_class" in KEY_FIELDS,
          "the cohort key must include the horizon (else long and short results merge)")
    rec(store, "CH-L1", "HK.00688", strategy="LONG_TERM", horizon="9m")
    rec(store, "CH-L2", "HK.00392", strategy="LONG_TERM", horizon="9m")
    rec(store, "CH-S1", "HK.00914", strategy="SHORT_TERM", horizon="20d")
    res = compute(store)
    check(len(res["cohorts"]) == 2,
          f"expected 2 cohorts (one per horizon), got {len(res['cohorts'])}: {list(res['cohorts'])}")
    longs = [k for k in res["cohorts"] if "LONG_TERM" in k]
    shorts = [k for k in res["cohorts"] if "SHORT_TERM" in k]
    check(len(longs) == 1 and len(shorts) == 1, f"horizon split wrong: {list(res['cohorts'])}")
    if longs and shorts:
        check(res["cohorts"][longs[0]]["n"] == 2 and res["cohorts"][shorts[0]]["n"] == 1,
              "per-horizon counts are wrong (n should be 2 long / 1 short)")
        check(res["cohorts"][shorts[0]]["learning_level"] == "OBSERVATION",
              "a single short-term outcome is an OBSERVATION, not a lesson")

    # ---- backward compatibility: records written before horizons existed -----------------------
    store2 = ArchStore(tmp / "arch2")
    legacy = {"cohort_id": "CH-OLD", "candidate_id": "HK.00005", "decision_time":
              "2026-09-19T12:00:00+09:00", "decision": "REJECT", "factor_profile": ["MACRO"],
              "evidence_class": "SUPPORTING", "candidate_class": "HK_EQUITY_LARGE",
              "policy_version": "futu_sim_policy v1", "regime_context": "normal",
              "benchmark_context": "HK.02800", "rejection_reason": "policy bar not met"}
    store2.append("cohort", legacy)
    r2 = compute(store2)
    check(len(r2["cohorts"]) == 1 and "UNKNOWN" in next(iter(r2["cohorts"])),
          f"a legacy record must group under UNKNOWN, got {list(r2['cohorts'])}")

    # ---- learning-speed arithmetic ------------------------------------------------------------
    fast = learning_speed(8, 6)
    check(fast["observations_per_year"] == 16.0, f"8 names @6m -> {fast['observations_per_year']}/yr")
    check(fast["months_to_cohort_n3"] == 2.2, f"8 names @6m -> {fast['months_to_cohort_n3']} months")
    slow = learning_speed(1, 12)
    check(slow["observations_per_year"] == 1.0 and slow["months_to_cohort_n3"] == 36.0,
          f"1 name @12m should need 3 years for n=3, got {slow}")
    check(learning_speed(0, 6)["months_to_cohort_n3"] is None, "zero names must not divide by zero")
    check(learning_speed(8, 1)["observations_per_year"] > fast["observations_per_year"],
          "a shorter horizon must produce MORE observations per year")

    # ---- invariants still hold -----------------------------------------------------------------
    inv = check_all(store, {"jobs_json": str(tmp / "none.json"), "halt_log": str(tmp / "none.jsonl")})
    inv.pop("_summary")
    offending = {k: v for k, v in inv.items() if v}
    check(not offending, f"invariants violated with the new key fields: {offending}")
    check(store.verify_chain() == [], f"chain problems: {store.verify_chain()}")

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-arch-horizons: OK — long/short results never share a cohort; a lone short-term outcome "
          "stays OBSERVATION; legacy records group under UNKNOWN; learning speed = breadth x horizon "
          "(8 names @6m -> 16 outcomes/yr -> n=3 in 2.2 months; 1 name @12m -> 3 years).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
