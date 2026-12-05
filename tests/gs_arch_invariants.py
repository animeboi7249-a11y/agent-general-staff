#!/usr/bin/env python3
# cql-regression: gs-arch-invariants H1
"""fixture: gs-arch-invariants — the 18 FINAL invariants must HOLD on a clean store and FIRE on a
violating one (teeth, both directions).

Mandate: Commander's GS Final Architecture, s25 (the invariant list) and s26 (implement, then run
failure injection; never weaken an invariant to make a test pass).

Method
  1. Build a COMPLIANT store in an isolated GS_ARCH_DIR (the real gs/arch is never touched).
  2. Assert check_all() reports zero violations.
  3. For each invariant, inject a record that breaks exactly that invariant by appending the JSONL
     line DIRECTLY (simulating a hand-edited store or a buggy writer that bypassed the contract),
     assert that invariant fires, then restore the store.
  4. Assert the CONTRACT layer independently refuses the same bad records when they go through the
     validated write path — so detection does not depend on a single mechanism.

Run: python tests/gs_arch_invariants.py
Exit 0 = every invariant held clean AND fired dirty; any miss is a FAILURE.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch import (
    ArchStore,
    Assessment,
    CohortRecord,
    ContractError,
    Decision,
    Evidence,
    ExecutionIntent,
    ExecutionResult,
    Factor,
    Mechanism,
    PolicyRecord,
    check_all,
    trace,
)

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def raw_append(store: ArchStore, layer: str, payload: dict) -> None:
    """Bypass the contract: write a bad record straight into the JSONL layer."""
    p = store.root / f"{layer}.jsonl"
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": payload.get("ts", "2026-09-20T00:00:00+09:00"), "layer": layer,
                            "payload": payload, "prev": "INJECTED", "hash": "injected"}, ensure_ascii=False) + "\n")


def pop_last(store: ArchStore, layer: str) -> None:
    p = store.root / f"{layer}.jsonl"
    lines = p.read_text(encoding="utf-8").splitlines()
    p.write_text("\n".join(lines[:-1]) + ("\n" if len(lines) > 1 else ""), encoding="utf-8")


def build_clean(store: ArchStore) -> None:
    store.append("raw_evidence", Evidence(
        evidence_id="EV-1", source="https://example.gov/notice/1", source_type="OFFICIAL_STATEMENT",
        timestamp="2026-09-20T10:00:00+09:00", event_time="2026-09-19T00:00:00+09:00",
        entity="HK.00914", topic="export_restriction",
        claim="Regulator announced an export restriction on input X", claim_type="FACT",
        evidence_class="SUPPORTING", reliability=0.8, freshness=0.9,
        provenance="https://example.gov/notice/1", evidence_layer="L2"))
    store.append("raw_evidence", Evidence(
        evidence_id="EV-2", source="gs/trading/smoke_2026-09-19.json", source_type="API_FACTS_LAYER",
        timestamp="2026-09-20T10:00:00+09:00", event_time="2026-09-19T00:00:00+09:00",
        entity="US.NVDA", topic="broker_state", claim="5 positions, cash -881958",
        claim_type="FACT", evidence_class="NEUTRAL", reliability=0.95, freshness=1.0,
        provenance="gs/trading/smoke_2026-09-19.json", evidence_layer="L1"))
    store.append("raw_evidence", Evidence(
        evidence_id="EV-3", source="https://example.com/industry/2", source_type="INDUSTRY_DATA",
        timestamp="2026-09-20T10:00:00+09:00", event_time="2026-09-18T00:00:00+09:00",
        entity="HK.00914", topic="competitor_capacity",
        claim="A competitor's capacity is constrained by the same restriction",
        claim_type="INTERPRETATION", evidence_class="CONTRADICTING", reliability=0.5, freshness=0.7,
        provenance="https://example.com/industry/2", evidence_layer="L2"))
    store.append("factor", Factor(
        factor_id="F-1", factor_class="REGULATION", statement="Export restriction on input X",
        direction="SUPPORTING", claim_type="FACT", evidence_ids=["EV-1"]))
    store.append("factor", Factor(
        factor_id="F-2", factor_class="COMPETITION", statement="Competitor capacity constrained",
        direction="CONTRADICTING", claim_type="INTERPRETATION", evidence_ids=["EV-3"]))
    store.append("mechanism", Mechanism(
        mechanism_id="M-1", event="Regulator restricts export of input X",
        steps=[{"step": 1, "statement": "supply availability changes", "evidence_ids": ["EV-1"]},
               {"step": 2, "statement": "competitor constraint increases", "evidence_ids": ["EV-3"]},
               {"step": 3, "statement": "company relative position may improve", "evidence_ids": ["EV-3"]}],
        industry_impact="cement capacity utilisation may shift",
        entity_impact="relative position may improve",
        uncertainty="magnitude and duration unknown; no volume data"))
    store.append("assessment", Assessment(
        assessment_id="A-1", candidate="HK.00914", created_at="2026-09-20T11:00:00+09:00",
        policy_version="futu_sim_policy v1", factors=["F-1", "F-2"],
        supporting_evidence=["EV-1"], contradicting_evidence=["EV-3"],
        assumptions=["the restriction stays in force through the horizon"],
        unknowns=["no volume/price data for input X", "no competitor filings yet"],
        mechanisms=["M-1"], dependencies=["EV-1 remains valid"],
        confidence=0.55, uncertainty="direction plausible, magnitude unmeasured",
        assessment_state="FINAL",
        red_team_result={"verdict": "WEAKENED", "checks": [{"kind": "source", "executed": True}]},
        contradiction_search={"queries": ["input X export restriction counter-evidence",
                                          "competitor capacity expansion"], "performed_at": "2026-09-20T10:30:00+09:00"}))
    store.append("decision", Decision(
        decision_id="D-1", candidate="HK.00914", decision_type="WATCH",
        decided_at="2026-09-20T12:00:00+09:00", policy_version="futu_sim_policy v1",
        why="mechanism plausible but magnitude unmeasured; no qualifying volume evidence",
        supported_by=["EV-1"], contradicted_by=["EV-3"], unknown=["volumes"],
        policy_status="evidence gate: layer-2 present but incomplete", required_next_action="request IR on volumes",
        assessment_id="A-1"))
    store.append("cohort", CohortRecord(
        cohort_id="CH-D-1", candidate_id="HK.00914", decision_time="2026-09-20T12:00:00+09:00",
        decision="WATCH", factor_profile=["REGULATION", "COMPETITION"], evidence_class="SUPPORTING",
        candidate_class="HK_EQUITY_LARGE", policy_version="futu_sim_policy v1",
        regime_context="UNKNOWN", benchmark_context="HK.02800"))
    store.append("execution", ExecutionIntent(
        intent_id="I-1", trading_day="2026-09-21", market="HK", symbol="HK.00914",
        intent="STOP_SELL", episode_id="EP-1", intended_qty=100.0,
        policy_version="futu_sim_policy v1", safety_action=False, window_exception=False,
        halt_checked=True, readback_before_submit=True, created_at="2026-09-20T12:04:00+09:00"))
    store.append("outcome", ExecutionResult(
        result_id="R-1", intent_id="I-1", episode_id="EP-1", state="MONITORED",
        ts="2026-09-20T12:05:00+09:00", writer="TOOL"))
    store.append("policy", PolicyRecord(
        policy_id="P-17", current_policy_version="futu_sim_policy v1",
        task_class="NON_STATIONARY", learning_level="OBSERVATION", cohort_n=1,
        promotion_state="NONE", recorded_at="2026-09-20T12:10:00+09:00"))


def clean_ctx(tmp: Path) -> dict:
    jobs = {"jobs": [{"id": "x1", "name": "GS-Futu-daily-snapshot", "enabled": True,
                      "schedule": {"kind": "cron", "expr": "10 5 * * 2-6"},
                      "repeat": {"times": None, "completed": 3},
                      "next_run_at": "2026-09-22T05:10:00+09:00"}]}
    jp = tmp / "jobs.json"
    jp.write_text(json.dumps(jobs), encoding="utf-8")
    halt = tmp / "halt_log.jsonl"
    halt.write_text(json.dumps({"action": "RELEASE", "who": "COMMANDER", "reason": "reviewed"}) + "\n",
                    encoding="utf-8")
    return {"jobs_json": str(jp), "halt_log": str(halt)}


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="gs_arch_fixture_"))
    try:
        store = ArchStore(tmp / "arch")
        build_clean(store)
        ctx = clean_ctx(tmp)

        # ---------------------------------------------------------------- direction 1: clean => hold
        res = check_all(store, ctx)
        summary = res.pop("_summary")
        for k, v in sorted(res.items()):
            check(not v, f"CLEAN store must satisfy {k} but got {v}")
        check(summary["violations"] == 0, f"clean store violations={summary['violations']}")

        # the audit trace must resolve every layer on a clean store
        t = trace(store, "D-1")
        check(t["assessment"].get("assessment_id") == "A-1", "audit: assessment layer not resolved")
        check(len(t["sources"]) == 2, f"audit: expected 2 sources, got {len(t['sources'])}")
        check(t["outcome"] and t["outcome"][0].get("state") == "MONITORED", "audit: outcome not resolved")

        # ---------------------------------------------------------------- direction 2: dirty => fire
        cases = []

        def case(inv: str, layer: str, payload: dict) -> None:
            raw_append(store, layer, payload)
            got = check_all(store, ctx)[inv]
            check(bool(got), f"TEETH: {inv} did not fire on its injected violation")
            pop_last(store, layer)
            cases.append(inv)

        case("INV-01", "assessment", {"assessment_id": "A-BAD1", "candidate": "X", "created_at":
              "2026-09-20T00:00:00+09:00", "policy_version": "v1", "supporting_evidence": [],
              "factors": [], "contradicting_evidence": [], "unknowns": [], "mechanisms": [],
              "confidence": 0.5, "assessment_state": "DRAFT"})
        case("INV-02", "decision", {"decision_id": "D-BAD2", "candidate": "X", "decision_type": "TRADE",
              "decided_at": "2026-09-20T00:00:00+09:00", "policy_version": "v1", "why": "cheap",
              "supported_by": ["EV-2"], "assessment_id": "A-1", "policy_status": "ok"})
        case("INV-03", "policy", {"policy_id": "P-BAD3", "current_policy_version": "v1",
              "learning_level": "POLICY_EVIDENCE", "cohort_n": 1, "promotion_state": "NONE"})
        case("INV-04", "policy", {"policy_id": "P-BAD4", "current_policy_version": "v1",
              "promotion_state": "PROMOTED", "cohort_n": 1, "validation_result": "",
              "counterfactual": "fingerprint counted twice", "measurable_change": ""})
        case("INV-05", "outcome", {"result_id": "R-BAD5", "intent_id": "I-1", "episode_id": "EP-B5",
              "state": "FILL_CONFIRMED", "ts": "2026-09-20T00:00:00+09:00", "broker_readback": False,
              "fill_qty": 10})
        raw_append(store, "outcome", {"result_id": "R-B6a", "intent_id": "I-1", "episode_id": "EP-B6",
                                      "state": "UNKNOWN", "ts": "2026-09-20T00:00:00+09:00"})
        raw_append(store, "outcome", {"result_id": "R-B6b", "intent_id": "I-1", "episode_id": "EP-B6",
                                      "state": "SELL_SUBMITTED", "ts": "2026-09-20T00:05:00+09:00"})
        check(bool(check_all(store, ctx)["INV-06"]), "TEETH: INV-06 did not fire")
        pop_last(store, "outcome"); pop_last(store, "outcome"); cases.append("INV-06")
        raw_append(store, "outcome", {"result_id": "R-B7a", "intent_id": "I-1", "episode_id": "EP-B7",
                                      "state": "PARTIALLY_FILLED", "ts": "2026-09-20T00:00:00+09:00",
                                      "unfilled_qty": 5, "filled_qty_after": 0})
        raw_append(store, "outcome", {"result_id": "R-B7b", "intent_id": "I-1", "episode_id": "EP-B7",
                                      "state": "FILL_CONFIRMED", "ts": "2026-09-20T00:10:00+09:00",
                                      "fill_qty": 5})
        check(bool(check_all(store, ctx)["INV-07"]), "TEETH: INV-07 did not fire")
        pop_last(store, "outcome"); pop_last(store, "outcome"); cases.append("INV-07")
        case("INV-08", "outcome", {"result_id": "R-BAD8", "intent_id": "I-1", "episode_id": "EP-B8",
              "state": "NOT_FILLED", "ts": "2026-09-20T00:00:00+09:00", "resolved": True})
        case("INV-09", "decision", {"decision_id": "D-BAD9", "candidate": "HK.00001",
              "decision_type": "REJECT", "decided_at": "2026-09-20T00:00:00+09:00",
              "policy_version": "v1", "why": "no evidence", "assessment_id": "A-1"})
        case("INV-10", "decision", {"decision_id": "D-BAD10", "candidate": "HK.00914",
              "decision_type": "WATCH", "decided_at": "2026-09-20T00:00:00+09:00",
              "policy_version": "", "why": "x", "assessment_id": "A-1"})
        raw_append(store, "raw_evidence", {"evidence_id": "EV-NOPROV", "source": "unknown",
                                           "source_type": "NEWS_REPORT", "timestamp":
                                           "2026-09-20T00:00:00+09:00", "event_time":
                                           "2026-09-19T00:00:00+09:00", "entity": "HK.00914",
                                           "topic": "rumour", "claim": "something happened",
                                           "claim_type": "HYPOTHESIS", "evidence_class": "SUPPORTING",
                                           "reliability": 0.3, "freshness": 0.4, "provenance": "",
                                           "evidence_layer": "L2"})
        raw_append(store, "assessment", {"assessment_id": "A-BAD11", "candidate": "HK.00914",
                                         "created_at": "2026-09-20T00:00:00+09:00",
                                         "policy_version": "v1", "assessment_state": "DRAFT",
                                         "confidence": 0.5, "supporting_evidence": ["EV-NOPROV"]})
        check(bool(check_all(store, ctx)["INV-11"]), "TEETH: INV-11 did not fire")
        pop_last(store, "assessment"); pop_last(store, "raw_evidence"); cases.append("INV-11")
        case("INV-12", "mechanism", {"mechanism_id": "M-BAD12", "event": "e",
              "steps": [{"step": 1, "statement": "s", "evidence_ids": ["EV-1"]},
                        {"step": 2, "statement": "t", "evidence_ids": ["EV-1"]}],
              "industry_impact": "i", "entity_impact": "c", "uncertainty": "u", "claim_type": "FACT"})
        case("INV-13", "execution", {"intent_id": "I-BAD13", "trading_day": "2026-09-21",
              "market": "US", "symbol": "US.NVDA", "intent": "STOP_SELL", "episode_id": "EP-B13",
              "intended_qty": 10, "policy_version": "v1", "safety_action": True,
              "window_exception": False, "halt_checked": True, "readback_before_submit": True})
        halt = Path(ctx["halt_log"])
        halt.write_text(json.dumps({"action": "RELEASE", "who": "GS", "reason": ""}) + "\n", encoding="utf-8")
        check(bool(check_all(store, ctx)["INV-14"]), "TEETH: INV-14 did not fire")
        halt.write_text(json.dumps({"action": "RELEASE", "who": "COMMANDER", "reason": "ok"}) + "\n",
                        encoding="utf-8")
        cases.append("INV-14")
        case("INV-15", "execution", {"intent_id": "I-BAD15-P7", "trading_day": "2026-09-21",
              "market": "US", "symbol": "US.NVDA", "intent": "EXIT", "episode_id": "EP-B15",
              "intended_qty": 1, "policy_version": "v1", "halt_checked": True,
              "readback_before_submit": True})
        jobs = json.loads(Path(ctx["jobs_json"]).read_text(encoding="utf-8"))
        jobs["jobs"].append({"id": "x2", "name": "GS-Futu-consumed", "enabled": True,
                             "schedule": {"kind": "cron", "expr": "5 22 * * 1-5"},
                             "repeat": {"times": None, "completed": 1}, "next_run_at": None})
        Path(ctx["jobs_json"]).write_text(json.dumps(jobs), encoding="utf-8")
        check(bool(check_all(store, ctx)["INV-16"]), "TEETH: INV-16 did not fire")
        jobs["jobs"] = jobs["jobs"][:-1]
        Path(ctx["jobs_json"]).write_text(json.dumps(jobs), encoding="utf-8")
        cases.append("INV-16")
        case("INV-17", "outcome", {"result_id": "R-BAD17", "intent_id": "I-1", "episode_id": "EP-B17",
              "state": "BROKER_ACCEPTED", "ts": "2026-09-20T00:00:00+09:00", "writer": "LLM"})
        case("INV-18", "policy", {"policy_id": "P-BAD18", "current_policy_version": "v1",
              "learning_level": "POLICY_CHANGE", "cohort_n": 9, "promotion_state": "PROMOTED",
              "cohort_key": {"ticker": "US.NVDA"}, "validation_result": "x",
              "measurable_change": "US.NVDA position_size 5->6", "out_of_sample": True,
              "rollback_state": "demote"})
        check(len(cases) == 18, f"expected 18 injected cases, got {len(cases)}")

        # ---------------------------------------------------------------- direction 3: contract refuses
        refusals = 0
        for bad in [
            lambda: store.append("outcome", ExecutionResult(
                result_id="R-C1", intent_id="I-1", episode_id="EP-C1", state="FILL_CONFIRMED",
                ts="2026-09-20T00:00:00+09:00", broker_readback=False, fill_qty=5)),
            lambda: store.append("decision", Decision(
                decision_id="D-C2", candidate="X", decision_type="TRADE",
                decided_at="2026-09-20T00:00:00+09:00", policy_version="v1", why="x",
                assessment_id="A-1")),
            lambda: store.append("factor", Factor(
                factor_id="F-C3", factor_class="REGULATION", statement="s", direction="SUPPORTING",
                claim_type="FACT", evidence_ids=[])),
            lambda: store.append("mechanism", Mechanism(
                mechanism_id="M-C4", event="e", steps=[{"step": 1, "statement": "s", "evidence_ids": ["EV-1"]}],
                industry_impact="i", entity_impact="c", uncertainty="", claim_type="FACT")),
            lambda: store.append("policy", PolicyRecord(
                policy_id="P-C5", current_policy_version="v1", learning_level="POLICY_CHANGE",
                cohort_n=1, promotion_state="NONE")),
        ]:
            try:
                bad()
            except ContractError:
                refusals += 1
        check(refusals == 5, f"contract layer refused {refusals}/5 bad records")

        # s7 teeth: a forecast field must be refused on ANY layer (it is not a convention, it is a check)
        try:
            store.append("assessment", {"assessment_id": "A-C6", "candidate": "X",
                                        "created_at": "2026-09-20T00:00:00+09:00",
                                        "policy_version": "v1", "supporting_evidence": ["EV-1"],
                                        "assessment_state": "DRAFT", "confidence": 0.5,
                                        "target_price": 12.0})
            check(False, "s7: a record carrying target_price was accepted")
        except ContractError as e:
            check("target_price" in str(e), f"s7 refusal did not name the field: {e}")

        # restoring the injected lines must return the store to zero violations
        final = check_all(store, ctx)
        final.pop("_summary")
        check(all(not v for v in final.values()),
              f"store not restored: {[(k, v) for k, v in final.items() if v]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-arch-invariants: OK — 18/18 held on a clean store, 18/18 fired on injected violations, "
          "5/5 refusals by the contract layer, audit trace resolved 4/4 layers.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
