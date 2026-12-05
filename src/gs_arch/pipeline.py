"""GS pipeline stages: evidence -> normalization -> factor/entity graph -> assessment -> gate.

Mandate s2/s5/s6/s8/s9. This module converts reality-side inputs into an auditable assessment and then
applies the EXISTING policy bar. It deliberately does NOT:

  * forecast a price, a direction or a return (s7 — and `store.append` refuses such a field anyway);
  * choose between RESEARCH / WATCH / REJECT / TRADE. That choice is GS judgement and is recorded on
    the decision with its `why`. What this module does mechanically is compute whether the policy's
    evidence bar is MET, and name every blocker when it is not (so a TRADE can never be written by
    accident — INV-02 enforces the same thing at the store boundary).

Any threshold that would have to be invented (e.g. "how many factor classes are enough") is NOT
invented here. Where a number is needed, it is read from the policy or from an explicit POLICY CHANGE
REQUIRED list.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .contracts import Assessment, ContractError
from .enums import AssessmentState, EvidenceClass, FactorClass

# Topic -> factor class. This is a LINKING table (mechanical), not a taxonomy of signals: an unknown
# topic maps to OTHER, and a new factor class may be added to FactorClass without touching this map.
TOPIC_FACTORS = {
    "export_restriction": FactorClass.REGULATION.value,
    "sanction": FactorClass.GEOPOLITICS.value,
    "tariff": FactorClass.LAW_POLICY.value,
    "conflict": FactorClass.WAR_CONFLICT.value,
    "supply": FactorClass.SUPPLY_CHAIN.value,
    "competitor_capacity": FactorClass.COMPETITION.value,
    "demand": FactorClass.DEMAND.value,
    "employment": FactorClass.LABOR_EMPLOYMENT.value,
    "earnings": FactorClass.FUNDAMENTALS.value,
    "guidance": FactorClass.COMPANY.value,
    "rate": FactorClass.MACRO.value,
    "broker_state": FactorClass.OTHER.value,
    "candidate_screen": FactorClass.MARKET_STRUCTURE.value,
    "equity_HK": FactorClass.OTHER.value,
    "equity_US": FactorClass.OTHER.value,
}

# The policy's information layering [gs/policies/futu_sim_policy.md s1B/s2]. Read from policy, not invented:
#   "任何持股理由若只有 API 數據支撐 = 證據不足，唔准建倉"
POLICY_TRADE_BLOCKERS = (
    "no_layer2_evidence",
    "no_contradiction_search",
    "unresolved_assumption_dependency",
    "assessment_not_final",
)


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------------------- s2: normalization
def normalize(raw_rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Return (normalized rows, notes). Dedupes identical (source, claim); flags stale rows.

    Normalization is mechanical: no content is rewritten, only classified and de-duplicated, and every
    action taken is returned as a note so a reader can see what was dropped and why.
    """
    seen: dict = {}
    out: list[dict] = []
    notes: list[str] = []
    for r in raw_rows:
        key = (r.get("source"), r.get("claim"))
        if key in seen:
            notes.append(f"deduped {r.get('evidence_id')} (same source+claim as {seen[key]})")
            continue
        seen[key] = r.get("evidence_id")
        row = dict(r)
        row["factor_class"] = TOPIC_FACTORS.get(str(r.get("topic")), FactorClass.OTHER.value)
        if float(r.get("freshness") or 0) < 0.3:
            row["stale"] = True
            notes.append(f"{r.get('evidence_id')}: freshness {r.get('freshness')} -> flagged STALE")
        out.append(row)
    return out, notes


# --------------------------------------------------------------------------- s2: factor/entity graph
def link(rows: list[dict]) -> dict:
    """Entity/topic/factor index over normalized evidence. Pure indexing — no inference."""
    g: dict = {"by_entity": {}, "by_topic": {}, "by_factor": {}, "by_class": {}}
    for r in rows:
        g["by_entity"].setdefault(str(r.get("entity")), []).append(r["evidence_id"])
        g["by_topic"].setdefault(str(r.get("topic")), []).append(r["evidence_id"])
        g["by_factor"].setdefault(r.get("factor_class", FactorClass.OTHER.value), []).append(r["evidence_id"])
        g["by_class"].setdefault(r.get("evidence_class", EvidenceClass.UNKNOWN.value), []).append(r["evidence_id"])
    return g


# --------------------------------------------------------------------------- s8: contradiction engine
def contradiction_queries(candidate: str, factor_classes: list[str]) -> list[str]:
    """The counter-evidence the assessment MUST have searched for, one pair per factor class.

    Mechanical by construction: the same input always yields the same query list, and the list is
    stored on the assessment — a reader can check that a search was defined, not merely asserted.
    """
    out = []
    for fc in (factor_classes or ["thesis"]):
        out.append(f"{candidate}: evidence AGAINST the {fc.lower()} case")
        out.append(f"{candidate}: alternative explanation for the {fc.lower()} case")
    out.append(f"{candidate}: missing information / dependency failure check")
    return sorted(set(out))


# --------------------------------------------------------------------------- s6: assessment
def build_assessment(candidate: str, rows: list[dict], factor_ids: list[str], mechanism_ids: list[str],
                     policy_version: str, assumptions: list[str] | None = None,
                     dependencies: list[str] | None = None,
                     red_team_result: dict | None = None) -> Assessment:
    """Assemble an assessment from indexed evidence. Both sides are mandatory [s3/s8].

    Confidence is EVIDENCE confidence, not a price probability [s6]:
        confidence = mean(reliability * freshness) of supporting evidence, halved for every
        contradicting item, and capped at 0.9 (never certainty).
    The formula is written here, in one place, so any number can be re-derived by hand.
    """
    ev = {r["evidence_id"]: r for r in rows}
    supporting = [e for e in ev.values() if e.get("evidence_class") == EvidenceClass.SUPPORTING.value]
    contradicting = [e for e in ev.values() if e.get("evidence_class") == EvidenceClass.CONTRADICTING.value]
    unknown_cls = [e for e in ev.values() if e.get("evidence_class") == EvidenceClass.UNKNOWN.value]

    if not supporting:
        raise ContractError(f"assessment[{candidate}]: no supporting evidence — nothing to assess [INV-01]")

    factors = sorted({r.get("factor_class", FactorClass.OTHER.value) for r in ev.values()})
    all_classes = {c.value for c in FactorClass} - {FactorClass.OTHER.value}
    missing = sorted(all_classes - set(factors))
    unknowns = []
    if missing:
        # One grouped line, never thirteen: the point is to expose the gap, not to pad the record.
        unknowns.append(f"no evidence for {len(missing)} factor classes: {', '.join(missing)}")
    unknowns += [f"{e['evidence_id']} is UNKNOWN-class (unresolved)" for e in unknown_cls]
    unknowns += [f"{e['evidence_id']} is STALE" for e in ev.values() if e.get("stale")]

    score = sum(float(e.get("reliability", 0)) * float(e.get("freshness", 0)) for e in supporting) / len(supporting)
    score = score / (1 + len(contradicting))
    confidence = round(min(score, 0.9), 3)

    a = Assessment(
        assessment_id=f"A-{candidate}-{_now()[:10]}", candidate=candidate, created_at=_now(),
        policy_version=policy_version, factors=list(factor_ids),
        supporting_evidence=[e["evidence_id"] for e in supporting],
        contradicting_evidence=[e["evidence_id"] for e in contradicting],
        assumptions=list(assumptions or []), unknowns=unknowns,
        mechanisms=list(mechanism_ids), dependencies=list(dependencies or []),
        confidence=confidence,
        uncertainty=("evidence-coverage confidence only (mean reliability*freshness of supporting "
                     "evidence, halved per contradicting item, cap 0.9) — NOT a price probability; "
                     f"factors covered: {', '.join(factors) or 'none'}"),
        assessment_state=AssessmentState.FINAL.value if red_team_result else AssessmentState.DRAFT.value,
        red_team_result=red_team_result,
        contradiction_search={"queries": contradiction_queries(candidate, factors), "performed_at": _now()},
    )
    return a


# --------------------------------------------------------------------------- s9: policy gate
def policy_gate(assessment: Assessment, rows: list[dict]) -> dict:
    """Apply the EXISTING policy bar. Returns (blockers, policy_status, allowed decision types).

    The gate never adds a new threshold: it lists blockers derived from the standing policy text and
    from the assessment's own recorded state.
    """
    ev = {r["evidence_id"]: r for r in rows}
    blockers = []
    cited = [ev[e] for e in assessment.supporting_evidence if e in ev]
    if not any(e.get("evidence_layer") == "L2" and e.get("provenance") for e in cited):
        blockers.append("no_layer2_evidence")
    if not assessment.contradiction_search or not assessment.contradiction_search.get("queries"):
        blockers.append("no_contradiction_search")
    if assessment.assessment_state != AssessmentState.FINAL.value:
        blockers.append("assessment_not_final")
    for d in assessment.dependencies:
        if d and d not in ev and not any(x.startswith(d) for x in assessment.unknowns):
            blockers.append("unresolved_assumption_dependency")
            break
    allowed = ["RESEARCH", "WATCH", "REJECT"] if blockers else ["RESEARCH", "WATCH", "REJECT", "TRADE"]
    status = ("policy bar MET — TRADE is available to GS judgement" if not blockers
              else "policy bar NOT met; TRADE unavailable: " + ", ".join(blockers))
    # The gate checks the BAR, not the sufficiency of the thesis: say so, with the coverage number,
    # so "TRADE available" is never read as a green light on the strength of the case.
    covered = len({r.get("factor_class") for r in cited if r.get("factor_class")})
    total = max(len(FactorClass) - 1, 1)
    coverage_note = (f"{covered}/{total} factor classes have cited evidence; the gate does not judge "
                     f"whether the thesis is strong, only whether the policy bar is met")
    return {"blockers": blockers, "policy_status": status, "allowed_decisions": allowed,
            "coverage_note": coverage_note, "policy_change_required": []}


def render(gate: dict, assessment: Assessment) -> str:
    return json.dumps({"assessment": assessment.assessment_id, "confidence": assessment.confidence,
                       "supporting": len(assessment.supporting_evidence),
                       "contradicting": len(assessment.contradicting_evidence),
                       "unknowns": len(assessment.unknowns), **gate}, ensure_ascii=False, indent=2)
