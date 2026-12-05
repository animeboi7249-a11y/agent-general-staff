#!/usr/bin/env python3
# cql-regression: gs-arch-exits H1
"""fixture: gs-arch-exits — the long book's exit rule (PC-9) must be CHECKABLE and must never order.

Commander 2026-09-20: the long book has no mechanical price stop; it exits when the thesis fails.
This fixture proves that "the thesis failed" is operational in terms of the architecture's own objects
(assumptions / dependencies / mechanisms / contradiction) and NOT a price threshold in disguise.

Asserts:
  * a LONG_TERM TRADE without a recorded invalidation condition is REFUSED by the contract   <- teeth;
  * each of the six trigger types fires on the right kind of evidence change                 <- teeth;
  * a thesis that nothing has contradicted reports NO trigger (no false alarms);
  * the engine exposes no order path (it reports REVIEW_REQUIRED, it does not sell);
  * the trigger vocabulary contains no price/forecast type.

Run: python tests/gs_arch_exits.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch import (
    ArchStore,
    Assessment,
    ContractError,
    Decision,
    Evidence,
    Factor,
    Mechanism,
    exits,
)
from gs_arch.exits import (
    TRIGGER_TYPES,
    check,
    record_assumption_failure,
    scan,
)

FAILS: list[str] = []


def check_it(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def ev(store: ArchStore, eid: str, topic: str, cls: str = "SUPPORTING", ts: str = "2026-09-20T10:00:00+09:00",
       claim: str = "claim", superseded_by: str | None = None) -> None:
    store.append("raw_evidence", Evidence(
        evidence_id=eid, source=f"https://x.gov/{eid}", source_type="OFFICIAL_STATEMENT",
        timestamp=ts, event_time="2026-09-19T00:00:00+09:00", entity="HK.00914", topic=topic,
        claim=claim, claim_type="FACT", evidence_class=cls, reliability=0.8, freshness=0.9,
        provenance=f"https://x.gov/{eid}", evidence_layer="L2", superseded_by=superseded_by))


def build(store: ArchStore, *, with_conditions: bool = True) -> None:
    ev(store, "EV-A", "export_restriction")
    store.append("factor", Factor(factor_id="F-1", factor_class="REGULATION",
                                  statement="Export restriction tightens supply", direction="SUPPORTING",
                                  claim_type="FACT", evidence_ids=["EV-A"]))
    store.append("mechanism", Mechanism(
        mechanism_id="M-1", event="Regulator restricts exports",
        steps=[{"step": 1, "statement": "supply availability changes", "evidence_ids": ["EV-A"]},
               {"step": 2, "statement": "relative position improves", "evidence_ids": ["EV-A"]}],
        industry_impact="capacity shifts", entity_impact="relative position improves",
        uncertainty="magnitude unknown"))
    store.append("assessment", Assessment(
        assessment_id="A-1", candidate="HK.00914", created_at="2026-09-20T11:00:00+09:00",
        policy_version="futu_sim_policy v1", factors=["F-1"], supporting_evidence=["EV-A"],
        contradicting_evidence=[], assumptions=["the restriction stays in force"],
        unknowns=["no volume data"], mechanisms=["M-1"], dependencies=["EV-A"],
        confidence=0.6, uncertainty="magnitude unmeasured", assessment_state="FINAL",
        red_team_result={"verdict": "UNTESTED"},
        contradiction_search={"queries": ["q"], "performed_at": "2026-09-20T10:30:00+09:00"}))
    store.append("decision", Decision(
        decision_id="D-1", candidate="HK.00914", decision_type="TRADE",
        decided_at="2026-09-20T12:00:00+09:00", policy_version="futu_sim_policy v1",
        why="mechanism plausible; long-horizon thesis", supported_by=["EV-A"],
        policy_status="bar met", assessment_id="A-1", strategy_class="LONG_TERM", horizon="9m",
        invalidation_conditions=(["the restriction is repealed"] if with_conditions else [])))


def fresh() -> ArchStore:
    tmp = Path(tempfile.mkdtemp(prefix="gs_arch_exits_"))
    store = ArchStore(tmp / "arch")
    build(store)
    return store


def main() -> int:
    # 0. the vocabulary must not contain a price/forecast trigger
    check_it(TRIGGER_TYPES == ("EVIDENCE_RETRACTED", "MECHANISM_BROKEN", "FACTOR_REVERSED",
                               "ASSUMPTION_FAILED", "DEPENDENCY_FAILED", "POLICY_HALT"),
             f"trigger vocabulary changed: {TRIGGER_TYPES}")
    check_it(not any(w in t for t in TRIGGER_TYPES for w in ("PRICE", "TARGET", "RETURN", "PCT")),
             "no trigger may be based on a price/return threshold (that would be a new signal)")
    check_it(not hasattr(exits, "sell_position") and not hasattr(exits, "place_order"),
             "the invalidation engine must expose NO order path")

    # 1. nothing contradicted -> no trigger, no false alarm
    store = fresh()
    r = check(store, store.current("decision")[0], halt_flag=Path("/nonexistent/flag"))
    check_it(r["triggers"] == [] and r["review_required"] is False,
             f"a clean thesis must not raise a trigger: {r['triggers']}")
    check_it(r["conditions_recorded"] == ["the restriction is repealed"],
             f"the entry conditions must be echoed back: {r['conditions_recorded']}")

    # 2. newer CONTRADICTING evidence on a topic the thesis relied on -> FACTOR_REVERSED
    ev(store, "EV-B", "export_restriction", cls="CONTRADICTING", ts="2026-09-21T10:00:00+09:00",
       claim="regulator exempted the input from the restriction")
    r = check(store, store.current("decision")[0], halt_flag=Path("/nonexistent/flag"))
    types = {t["type"] for t in r["triggers"]}
    check_it("FACTOR_REVERSED" in types, f"expected FACTOR_REVERSED, got {types}")
    check_it("MECHANISM_BROKEN" in types, f"expected MECHANISM_BROKEN, got {types}")
    check_it(r["review_required"] is True, "a contradicted thesis must require a review")

    # 3. superseding a supporting item -> EVIDENCE_RETRACTED + DEPENDENCY_FAILED
    store = fresh()
    ev(store, "EV-A2", "export_restriction", ts="2026-09-21T10:00:00+09:00", superseded_by="EV-A2")
    store.append("raw_evidence", Evidence(
        evidence_id="EV-C", source="https://x.gov/EV-C", source_type="OFFICIAL_STATEMENT",
        timestamp="2026-09-21T10:00:00+09:00", event_time="2026-09-21T00:00:00+09:00",
        entity="HK.00914", topic="export_restriction", claim="EV-A corrected", claim_type="FACT",
        evidence_class="NEUTRAL", reliability=0.9, freshness=0.9, provenance="https://x.gov/EV-C",
        evidence_layer="L2"))
    # mark the original as superseded (append-only: a NEW state for the same id)
    store.append("raw_evidence", Evidence(
        evidence_id="EV-A", source="https://x.gov/EV-A", source_type="OFFICIAL_STATEMENT",
        timestamp="2026-09-20T10:00:00+09:00", event_time="2026-09-19T00:00:00+09:00",
        entity="HK.00914", topic="export_restriction", claim="claim", claim_type="FACT",
        evidence_class="SUPPORTING", reliability=0.8, freshness=0.9,
        provenance="https://x.gov/EV-A", evidence_layer="L2", superseded_by="EV-C"))
    r = check(store, store.current("decision")[0], halt_flag=Path("/nonexistent/flag"))
    types = {t["type"] for t in r["triggers"]}
    check_it("EVIDENCE_RETRACTED" in types, f"expected EVIDENCE_RETRACTED, got {types}")
    check_it("DEPENDENCY_FAILED" in types, f"expected DEPENDENCY_FAILED, got {types}")

    # 4. an explicitly recorded assumption failure -> ASSUMPTION_FAILED
    store = fresh()
    ev(store, "EV-D", "assumption_failure", cls="CONTRADICTING", ts="2026-09-21T10:00:00+09:00",
       claim="the restriction stays in force: FALSE, it was repealed on 2026-09-21")
    r = check(store, store.current("decision")[0], halt_flag=Path("/nonexistent/flag"))
    check_it("ASSUMPTION_FAILED" in {t["type"] for t in r["triggers"]},
             f"expected ASSUMPTION_FAILED, got {r['triggers']}")

    # 5. the market-level backstop -> POLICY_HALT
    store = fresh()
    flag = Path(tempfile.mkdtemp(prefix="gs_arch_flag_")) / "STOP_TRADING.flag"
    flag.write_text("{}", encoding="utf-8")
    r = check(store, store.current("decision")[0], halt_flag=flag)
    check_it("POLICY_HALT" in {t["type"] for t in r["triggers"]}, "the halt flag must raise POLICY_HALT")
    check_it(scan(store, flag)["review_required"] == ["HK.00914"], "scan must name the position")

    # 6. TEETH: a LONG_TERM trade with no invalidation condition is refused at the contract
    tmp = Path(tempfile.mkdtemp(prefix="gs_arch_exits_neg_"))
    store_neg = ArchStore(tmp / "arch")
    try:
        build(store_neg, with_conditions=False)
        check_it(False, "a LONG_TERM TRADE with no invalidation condition was accepted")
    except ContractError as e:
        check_it("invalidation condition" in str(e), f"wrong refusal text: {e}")

    # 7. a SHORT_TERM trade does not need an entry condition (it has a real price stop instead)
    store_s = fresh()
    store_s.append("decision", Decision(
        decision_id="D-S", candidate="HK.00392", decision_type="TRADE",
        decided_at="2026-09-20T12:05:00+09:00", policy_version="futu_sim_policy v1", why="short book",
        supported_by=["EV-A"], policy_status="bar met", assessment_id="A-1",
        strategy_class="SHORT_TERM", horizon="20d"))
    check_it(len(scan(store_s)["results"]) == 2, "the short-term trade should also be scanned")

    # 8. TEETH: ASSUMPTION_FAILED needs a PRODUCER, otherwise it is dead code dressed as a safety net.
    store = fresh()
    before = check(store, store.current("decision")[0], halt_flag=Path("/nonexistent/flag"))
    check_it("ASSUMPTION_FAILED" not in {t["type"] for t in before["triggers"]},
             "no assumption death recorded yet -> the trigger must not fire")
    record_assumption_failure(
        store, evidence_id="EV-AF", entity="HK.00914",
        assumption="the restriction stays in force", claim="repealed on 2026-09-21",
        source="https://regulator.gov/repeal")
    after = check(store, store.current("decision")[0], halt_flag=Path("/nonexistent/flag"))
    check_it("ASSUMPTION_FAILED" in {t["type"] for t in after["triggers"]},
             f"the sanctioned producer must make the trigger fire, got {after['triggers']}")
    check_it(after["review_required"] is True, "a dead assumption must force a review")

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-arch-exits: OK — long-term entry without a stated invalidation condition is refused; "
          "6/6 trigger types fire on the right evidence change; a clean thesis raises none; the engine "
          "reports REVIEW_REQUIRED and exposes no order path.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
