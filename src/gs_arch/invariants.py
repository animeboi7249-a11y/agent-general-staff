"""The 18 FINAL INVARIANTS (mandate s25) as executable checks.

Each function returns a list of violation strings; an empty list means the invariant holds. Nothing
here is a "soft warning": these are the assertions a reviewer or a cron check runs, and the failure
injection fixture in `tests/gs_arch_invariants.py` proves each one has teeth (it rebuilds a
store that violates the invariant and asserts the check fires).

INV-16 is a SCHEDULER invariant and reads the live `cron/jobs.json`, because the defect it guards
against (a manual fire consuming a one-shot) is a scheduler property, not a store property.
"""
from __future__ import annotations

import json
from pathlib import Path

from .enums import DecisionType, ExecutionState, LearningLevel
from .store import ArchStore

BROKER_CONFIRMED_STATES = (ExecutionState.FILL_CONFIRMED.value, ExecutionState.BROKER_ACCEPTED.value)
TICKER_RE = ("US.", "HK.")


def _ev_index(store: ArchStore) -> dict:
    idx = {}
    for layer in ("raw_evidence", "normalized_evidence"):
        for p in store.current(layer):
            idx[p["evidence_id"]] = p
    return idx


def _qualifying(ev: dict) -> bool:
    """Policy evidence bar [policy s1B/s2]: layer-2 AND source-backed."""
    return ev.get("evidence_layer") == "L2" and bool(ev.get("provenance"))


def _results_by_episode(store: ArchStore) -> dict:
    out: dict = {}
    for p in store.current("outcome"):
        out.setdefault(p["episode_id"], []).append(p)
    return out


# --------------------------------------------------------------------------------- the 18 checks
def inv_01_no_evidence_no_assessment(store: ArchStore, ctx: dict) -> list[str]:
    ev = _ev_index(store)
    bad = []
    for a in store.current("assessment"):
        if not a.get("supporting_evidence"):
            bad.append(f"INV-01 {a['assessment_id']}: assessment with no supporting evidence")
        for eid in a.get("supporting_evidence", []) + a.get("contradicting_evidence", []):
            if eid not in ev:
                bad.append(f"INV-01 {a['assessment_id']}: cites unknown evidence '{eid}'")
    return bad


def inv_02_no_qualifying_evidence_no_trade(store: ArchStore, ctx: dict) -> list[str]:
    ev = _ev_index(store)
    bad = []
    for d in store.current("decision"):
        if d.get("decision_type") != DecisionType.TRADE.value:
            continue
        cited = [e for e in d.get("supported_by", []) if e in ev]
        if not cited:
            bad.append(f"INV-02 {d['decision_id']}: TRADE with no known evidence")
        elif not any(_qualifying(ev[e]) for e in cited):
            bad.append(f"INV-02 {d['decision_id']}: TRADE with no QUALIFYING (layer-2, source-backed) evidence")
    return bad


def inv_03_single_outcome_no_lesson(store: ArchStore, ctx: dict) -> list[str]:
    bad = []
    lv = [l.value for l in (LearningLevel.POLICY_EVIDENCE, LearningLevel.POLICY_REVIEW,
                            LearningLevel.POLICY_CHANGE)]
    for p in store.current("policy"):
        if p.get("learning_level") in lv and int(p.get("cohort_n") or 0) < 3:
            bad.append(f"INV-03 {p['policy_id']}: {p['learning_level']} from cohort n={p.get('cohort_n')}")
    return bad


def inv_04_repeated_is_not_a_policy_change(store: ArchStore, ctx: dict) -> list[str]:
    """A fingerprint reaching REPEATED makes an investigation eligible — never a policy change."""
    bad = []
    for p in store.current("policy"):
        if p.get("promotion_state") != "PROMOTED":
            continue
        if not p.get("validation_result") or not p.get("measurable_change"):
            bad.append(f"INV-04 {p['policy_id']}: PROMOTED without validation_result/measurable_change")
        basis = str(p.get("counterfactual", "")) + str(p.get("validation_result", ""))
        if "fingerprint" in basis.lower() and int(p.get("cohort_n") or 0) < 3:
            bad.append(f"INV-04 {p['policy_id']}: promotion rests on a fingerprint count alone")
    return bad


def inv_05_ack_is_not_fill(store: ArchStore, ctx: dict) -> list[str]:
    bad = []
    for r in store.current("outcome"):
        if r.get("state") == ExecutionState.FILL_CONFIRMED.value and not r.get("broker_readback"):
            bad.append(f"INV-05 {r['result_id']}: FILL_CONFIRMED without broker read-back")
    return bad


def inv_06_unknown_requires_readback_before_retry(store: ArchStore, ctx: dict) -> list[str]:
    bad = []
    for ep, rows in _results_by_episode(store).items():
        unknown_at = None
        for i, r in enumerate(rows):
            if r.get("state") == ExecutionState.UNKNOWN.value:
                unknown_at = i
                continue
            if unknown_at is not None and r.get("state") == ExecutionState.SELL_SUBMITTED.value:
                prior_read = any(x.get("broker_readback") for x in rows[unknown_at:i])
                if not prior_read:
                    bad.append(f"INV-06 {ep}: re-submitted after UNKNOWN with no intervening read-back")
                unknown_at = None
    return bad


def inv_07_partial_is_not_complete(store: ArchStore, ctx: dict) -> list[str]:
    bad = []
    for ep, rows in _results_by_episode(store).items():
        partial = [r for r in rows if r.get("state") == ExecutionState.PARTIALLY_FILLED.value]
        confirmed = [r for r in rows if r.get("state") == ExecutionState.FILL_CONFIRMED.value]
        if partial and confirmed:
            for r in partial:
                if float(r.get("unfilled_qty") or 0) > 0 and float(r.get("filled_qty_after") or 0) <= 0:
                    bad.append(f"INV-07 {ep}: partial fill treated as a completed stop")
    return bad


def inv_08_not_filled_is_not_resolved(store: ArchStore, ctx: dict) -> list[str]:
    bad = []
    for ep, rows in _results_by_episode(store).items():
        last = rows[-1] if rows else None
        if last and last.get("state") == ExecutionState.NOT_FILLED.value and last.get("resolved"):
            bad.append(f"INV-08 {ep}: NOT_FILLED marked resolved (an episode outlives a day order)")
        for r in rows:
            if r.get("state") == ExecutionState.NOT_FILLED.value and r.get("episode_closed"):
                bad.append(f"INV-08 {ep}: NOT_FILLED closed the episode")
    return bad


def inv_09_rejected_stays_observable(store: ArchStore, ctx: dict) -> list[str]:
    covered = {c.get("candidate_id") for c in store.current("cohort")}
    bad = []
    for d in store.current("decision"):
        if d.get("candidate") not in covered:
            bad.append(f"INV-09 {d['decision_id']} ({d['decision_type']}): no cohort record -> not observable")
    return bad


def inv_10_decision_retains_policy_version(store: ArchStore, ctx: dict) -> list[str]:
    return [f"INV-10 {d['decision_id']}: missing policy_version"
            for d in store.current("decision") if not d.get("policy_version")]


def inv_11_assessment_retains_provenance(store: ArchStore, ctx: dict) -> list[str]:
    ev = _ev_index(store)
    bad = []
    for a in store.current("assessment"):
        for eid in a.get("supporting_evidence", []):
            e = ev.get(eid)
            if e and not e.get("provenance"):
                bad.append(f"INV-11 {a['assessment_id']}: evidence '{eid}' has no provenance")
    for m in store.current("mechanism"):
        for s in m.get("steps", []):
            for eid in s.get("evidence_ids", []):
                if eid not in ev:
                    bad.append(f"INV-11 {m['mechanism_id']}: step cites unknown evidence '{eid}'")
    return bad


def inv_12_fact_vs_inference(store: ArchStore, ctx: dict) -> list[str]:
    """A causal chain is never a bare fact, and a non-fact basis needs a stated uncertainty [s23]."""
    bad = []
    for m in store.current("mechanism"):
        if m.get("claim_type") == "FACT":
            bad.append(f"INV-12 {m['mechanism_id']}: mechanism typed FACT")
        if not m.get("uncertainty"):
            bad.append(f"INV-12 {m['mechanism_id']}: causal claim without uncertainty")
    for a in store.current("assessment"):
        nonfact = [e for e in _ev_index(store).values() if e.get("claim_type") != "FACT"]
        if a.get("assessment_state") == "FINAL" and nonfact and not a.get("uncertainty"):
            bad.append(f"INV-12 {a['assessment_id']}: FINAL on non-fact claims with no uncertainty")
    return bad


def inv_13_stop_loss_window_exception_recorded(store: ArchStore, ctx: dict) -> list[str]:
    bad = []
    intents = {i["intent_id"]: i for i in store.current("execution")
               if "intent_id" in i}
    for i in intents.values():
        if i.get("safety_action") and not i.get("window_exception"):
            bad.append(f"INV-13 {i['intent_id']}: safety action without a recorded window exception")
    for r in store.current("outcome"):
        it = intents.get(r.get("intent_id"))
        if it and it.get("safety_action") and r.get("state") == ExecutionState.REFUSED_POLICY_WINDOW.value:
            bad.append(f"INV-13 {r['result_id']}: a stop-loss safety action was refused by the window")
    return bad


def inv_14_stop_trading_not_silently_released(store: ArchStore, ctx: dict) -> list[str]:
    p = Path(ctx["halt_log"]) if ctx.get("halt_log") else None
    if not p or not p.exists():
        return []
    bad = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        if r.get("action") == "RELEASE":
            if str(r.get("who", "")).upper() != "COMMANDER":
                bad.append(f"INV-14 release by '{r.get('who')}' (only the Commander may clear the halt)")
            if not r.get("reason"):
                bad.append("INV-14 release with no reason recorded")
    return bad


def inv_15_p7_review_is_not_auto_exit(store: ArchStore, ctx: dict) -> list[str]:
    bad = []
    for i in store.current("execution"):
        blob = json.dumps(i, ensure_ascii=False).upper()
        if "P7" in blob and i.get("intent") in ("EXIT", "STOP_SELL"):
            bad.append(f"INV-15 {i.get('intent_id')}: a P7 review produced an order (review != forced exit)")
    return bad


def inv_16_manual_fire_preserves_recurrence(store: ArchStore, ctx: dict) -> list[str]:
    """A recurring job must still have a next run after any manual fire / restart / duplicate tick."""
    jobs_path = Path(ctx["jobs_json"]) if ctx.get("jobs_json") else None
    if not jobs_path or not jobs_path.exists():
        # Nothing to assert about a file that is not there: the dedicated guard
        # (scripts/gs_scheduler_guard.py) is what fails loudly on an unreadable jobs.json.
        return []
    data = json.loads(jobs_path.read_text(encoding="utf-8"))
    jobs = data.get("jobs", data) if isinstance(data, dict) else data
    if isinstance(jobs, dict):
        jobs = list(jobs.values())
    bad = []
    for j in jobs:
        name = j.get("name") or j.get("id") or "?"
        if not str(name).startswith("GS"):
            continue
        sched = j.get("schedule") or {}
        if sched.get("kind") != "cron":
            continue
        rep = j.get("repeat")
        if not isinstance(rep, dict):
            bad.append(f"INV-16 {name}: repeat is {type(rep).__name__}, must be a dict")
        if j.get("enabled") and not j.get("next_run_at"):
            bad.append(f"INV-16 {name}: recurring job with no next_run_at (consumed)")
        if isinstance(rep, dict) and rep.get("times") is not None:
            bad.append(f"INV-16 {name}: recurring job with a finite repeat limit {rep.get('times')}")
    return bad


def inv_17_no_llm_state_over_broker_truth(store: ArchStore, ctx: dict) -> list[str]:
    bad = []
    for r in store.current("outcome"):
        if r.get("writer") == "LLM" and r.get("state") in BROKER_CONFIRMED_STATES:
            bad.append(f"INV-17 {r['result_id']}: LLM writer asserting '{r['state']}'")
    return bad


def inv_18_no_single_ticker_policy_mutation(store: ArchStore, ctx: dict) -> list[str]:
    bad = []
    lv = [l.value for l in (LearningLevel.POLICY_EVIDENCE, LearningLevel.POLICY_REVIEW,
                            LearningLevel.POLICY_CHANGE)]
    for p in store.current("policy"):
        if p.get("learning_level") not in lv:
            continue
        key = json.dumps(p.get("cohort_key") or {}, ensure_ascii=False)
        if any(t in key for t in TICKER_RE):
            bad.append(f"INV-18 {p['policy_id']}: cohort key is ticker-scoped -> learn at class level")
        if p.get("promotion_state") == "PROMOTED":
            chg = str(p.get("measurable_change", ""))
            if any(t in chg for t in TICKER_RE) and int(p.get("cohort_n") or 0) < 3:
                bad.append(f"INV-18 {p['policy_id']}: policy changed on a single ticker outcome")
    return bad


INVARIANTS = {
    "INV-01": inv_01_no_evidence_no_assessment,
    "INV-02": inv_02_no_qualifying_evidence_no_trade,
    "INV-03": inv_03_single_outcome_no_lesson,
    "INV-04": inv_04_repeated_is_not_a_policy_change,
    "INV-05": inv_05_ack_is_not_fill,
    "INV-06": inv_06_unknown_requires_readback_before_retry,
    "INV-07": inv_07_partial_is_not_complete,
    "INV-08": inv_08_not_filled_is_not_resolved,
    "INV-09": inv_09_rejected_stays_observable,
    "INV-10": inv_10_decision_retains_policy_version,
    "INV-11": inv_11_assessment_retains_provenance,
    "INV-12": inv_12_fact_vs_inference,
    "INV-13": inv_13_stop_loss_window_exception_recorded,
    "INV-14": inv_14_stop_trading_not_silently_released,
    "INV-15": inv_15_p7_review_is_not_auto_exit,
    "INV-16": inv_16_manual_fire_preserves_recurrence,
    "INV-17": inv_17_no_llm_state_over_broker_truth,
    "INV-18": inv_18_no_single_ticker_policy_mutation,
}


def check_all(store: ArchStore, ctx: dict | None = None) -> dict:
    """Run every invariant. Returns {inv_id: [violations]} plus a summary."""
    ctx = ctx or {}
    out = {k: fn(store, ctx) for k, fn in sorted(INVARIANTS.items())}
    out["_summary"] = {
        "checked": len(INVARIANTS),
        "violations": sum(len(v) for k, v in out.items() if not k.startswith("_")),
        "failing": sorted(k for k, v in out.items() if v and not k.startswith("_")),
    }
    return out
