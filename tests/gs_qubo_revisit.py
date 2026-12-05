#!/usr/bin/env python3
# cql-regression: gs-qubo-revisit H1
"""fixture: gs-qubo-revisit — the "revisit GPU/QUBO at >=40 candidates" reminder must actually fire.

A revisit trigger that always reports "not met" is decoration. This fixture proves the counter MOVES
with the store, that a blocked candidate does not count, and that an unreadable store reports UNKNOWN
rather than a comfortable zero.

Asserts (teeth marked *):
  * 39 -> not met, 40 -> met, 41 -> met                                        *
  * a gate-PASSING assessment raises the count to 1                            *
  * an assessment that FAILS the gate does not count                           *
  * an unreadable store gives met=None (UNKNOWN), never False                  *
  * the trigger is labelled RESEARCH_REVISIT and carries no order authority    *

Run: python tests/gs_qubo_revisit.py
"""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch import ArchStore, Assessment, Evidence
from gs_arch.revisit import REVISIT_TRIGGERS, check, evaluate

FAILS: list[str] = []


def check_it(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def l2(store: ArchStore, eid: str) -> None:
    store.append("raw_evidence", Evidence(
        evidence_id=eid, source=f"https://regulator.gov/{eid}", source_type="OFFICIAL_STATEMENT",
        timestamp="2026-09-20T10:00:00+09:00", event_time="2026-09-19T00:00:00+09:00",
        entity="HK.00688", topic="export_restriction", claim="restriction in force", claim_type="FACT",
        evidence_class="SUPPORTING", reliability=0.8, freshness=0.9,
        provenance=f"https://regulator.gov/{eid}", evidence_layer="L2"))


def assessment(store: ArchStore, aid: str, candidate: str, *, passing: bool) -> None:
    # A FINAL assessment must carry a contradiction search and non-empty unknowns (contract rules),
    # so "not passing the gate" is expressed as the gate's own blocker instead: cite evidence that is
    # not in the store, which trips 'no_layer2_evidence' — a blocker GS can really produce.
    cited = [aid.replace("A", "EV")] if passing else ["EV-NOT-IN-STORE"]
    store.append("assessment", Assessment(
        assessment_id=aid, candidate=candidate, created_at="2026-09-20T11:00:00+09:00",
        policy_version="futu_sim_policy v1.1", factors=[], supporting_evidence=cited,
        contradicting_evidence=[], assumptions=[], mechanisms=[], dependencies=[],
        confidence=0.6, uncertainty="unmeasured", assessment_state="FINAL",
        red_team_result={"verdict": "UNTESTED"},
        unknowns=["no volume data"],
        contradiction_search={"queries": ["q"], "performed_at": "2026-09-20T10:30:00+09:00"}))


def with_store(fn) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="gs_revisit_"))
    old = os.environ.get("GS_ARCH_DIR")
    os.environ["GS_ARCH_DIR"] = str(tmp / "arch")
    try:
        fn()
    finally:
        if old is None:
            os.environ.pop("GS_ARCH_DIR", None)
        else:
            os.environ["GS_ARCH_DIR"] = old


def main() -> int:
    # 1. the threshold itself
    check_it(evaluate(39)["met"] is False, "39 candidates must not fire the revisit")
    check_it(evaluate(40)["met"] is True, "40 candidates must fire the revisit")
    check_it(evaluate(41)["met"] is True, "41 candidates must fire the revisit")
    check_it(evaluate(0)["met"] is False, "the current real state (0) must not fire")

    # 2. labelling: research reminder, not a policy threshold with order authority
    t = REVISIT_TRIGGERS["QUBO_GPU"]
    check_it(t["kind"] == "RESEARCH_REVISIT", f"kind={t['kind']}")
    check_it("not a policy threshold" in t["note"], "the note must deny policy authority")
    r = evaluate(40)
    check_it(not any(k in r for k in ("buy", "sell", "order", "exposure", "position_limit")),
             "the trigger must expose no order/exposure authority")

    # 3. empty store -> 0, not met
    def empty_case() -> None:
        res = check()
        check_it(res.get("passing") == 0, f"empty store passage should be 0, got {res}")
        check_it(res["met"] is False, "an empty store must not fire the revisit")
    with_store(empty_case)

    # 4. TEETH: a gate-passing assessment raises the count; a blocked one is counted separately
    def passing_case() -> None:
        store = ArchStore(Path(os.environ["GS_ARCH_DIR"]))
        l2(store, "EV-1")
        assessment(store, "A-1", "HK.00688", passing=True)
        assessment(store, "A-2", "HK.00392", passing=False)
        res = check()
        check_it(res.get("passing") == 1, f"exactly one gate-passing candidate must be counted, got {res}")
        check_it(res.get("blocked_candidates") == 1, f"blocked_candidates={res.get('blocked_candidates')}")
    with_store(passing_case)

    # 5. TEETH: an assessment that fails the gate must NOT be counted as passing
    def blocked_case() -> None:
        store = ArchStore(Path(os.environ["GS_ARCH_DIR"]))
        l2(store, "EV-1")
        assessment(store, "A-1", "HK.00688", passing=False)      # no contradiction search -> blocked
        res = check()
        check_it(res.get("passing") == 0, f"a blocked candidate must not count, got {res}")
        check_it(res.get("blocked_candidates") == 1, "the blocked candidate must be reported as blocked")
    with_store(blocked_case)

    # 6. TEETH: an unreadable store is UNKNOWN, never a comfortable False
    def broken_case() -> None:
        f = Path(tempfile.mkdtemp(prefix="gs_revisit_f_")) / "afile"
        f.write_text("x", encoding="utf-8")
        old = os.environ["GS_ARCH_DIR"]
        os.environ["GS_ARCH_DIR"] = str(f / "arch")             # parent is a FILE -> cannot mkdir
        try:
            res = check()
            check_it(res.get("passing") is None, f"unreadable store must report passing=None, got {res}")
            check_it(res.get("met") is None, f"unreadable store must report met=None (UNKNOWN), got {res}")
            check_it("UNKNOWN" in res.get("detail", ""), "the detail must say UNKNOWN")
        finally:
            os.environ["GS_ARCH_DIR"] = old
    with_store(broken_case)

    # 7. TEETH: the daily guard must actually REPORT it. A trigger wired into nothing is a slogan, so
    #    this drives the real guard function against a store holding 40 gate-passing candidates.
    def guard_case() -> None:
        store = ArchStore(Path(os.environ["GS_ARCH_DIR"]))
        for i in range(40):
            l2(store, f"EV-{i:02d}")
            assessment(store, f"A-{i:02d}", f"HK.{i:05d}", passing=True)
        guard = importlib.import_module("gs_scheduler_guard")
        probs = guard._revisit_problems()
        check_it(any("DUE" in p for p in probs),
                 f"the daily guard must report REVISIT DUE at 40 candidates, got {probs}")
        check_it(not any("UNKNOWN" in p for p in probs),
                 f"a readable store must not be reported as UNKNOWN: {probs}")
    with_store(guard_case)

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-qubo-revisit: OK — the counter moves with the store, blocked candidates do not count, "
          "and an unreadable store reports UNKNOWN instead of a false 'clear'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
