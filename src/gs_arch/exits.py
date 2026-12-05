"""Thesis-invalidation engine — the LONG book's exit rule (PC-9, Commander 2026-09-20).

Commander's decision: the long book has **no mechanical price stop**; it exits when *the thesis fails*.
That sentence is only usable if "the thesis failed" is checkable, so it is defined here using the
architecture's own objects (assumptions, dependencies, mechanisms, contradiction) rather than any new
price threshold — inventing a threshold would be a new entry/exit signal, which the mandate forbids.

The engine REPORTS triggers; it never sells. A trigger puts the position into REVIEW_REQUIRED and GS
must then record a decision (hold / reduce / exit) with reasons. Auto-selling on a reported trigger
would be exactly the "LLM/rule invents a signal" failure the mandate rules out.

Six trigger types, all checkable against the layers:
  EVIDENCE_RETRACTED  a supporting evidence item is superseded
  MECHANISM_BROKEN    a mechanism step's evidence is contradicted by newer evidence
  FACTOR_REVERSED     a factor that carried the thesis is contradicted by newer evidence
  ASSUMPTION_FAILED   an explicitly recorded assumption-failure lands (topic=assumption_failure)
  DEPENDENCY_FAILED   a recorded dependency (an evidence id) is superseded
  POLICY_HALT         the market-level STOP_TRADING flag exists (the -20% drawdown backstop)
"""
from __future__ import annotations

from pathlib import Path

from .store import ArchStore

TRIGGER_TYPES = ("EVIDENCE_RETRACTED", "MECHANISM_BROKEN", "FACTOR_REVERSED", "ASSUMPTION_FAILED",
                 "DEPENDENCY_FAILED", "POLICY_HALT")


def _evidence(store: ArchStore) -> dict:
    out: dict = {}
    for layer in ("raw_evidence", "normalized_evidence"):
        for e in store.current(layer):
            out[e["evidence_id"]] = e
    return out


def _new_since(store: ArchStore, assessment: dict) -> list[dict]:
    """Evidence that arrived after the assessment and was not cited by it."""
    cited = set(assessment.get("supporting_evidence", [])) | set(assessment.get("contradicting_evidence", []))
    created = str(assessment.get("created_at") or "")
    fresh = []
    for e in _evidence(store).values():
        if e["evidence_id"] in cited:
            continue
        if created and str(e.get("timestamp") or "") <= created:
            continue
        fresh.append(e)
    return fresh


def record_assumption_failure(store: ArchStore, *, evidence_id: str, entity: str, assumption: str,
                             claim: str, source: str, event_time: str = "") -> str:
    """The SANCTIONED producer for the ASSUMPTION_FAILED trigger.

    When this trigger was first written it read `topic == "assumption_failure"` — but nothing in the
    fleet writes that topic, so the trigger could never fire: dead code dressed as a safety net. A
    trigger without a producer is not a control. This function is the producer, and it is the only
    supported way to record an assumption death, so the convention is implemented rather than hoped for.

    GS must call this when it judges a recorded assumption to be dead, citing the L2 source that killed
    it. The trigger then fires on the next scan and the position goes to REVIEW_REQUIRED.
    """
    from .contracts import Evidence, now_iso
    ev = Evidence(
        evidence_id=evidence_id, source=source, source_type="OFFICIAL_STATEMENT",
        timestamp=now_iso(), event_time=event_time or now_iso(), entity=entity,
        topic="assumption_failure", claim=f"{assumption} — FALSIFIED: {claim}", claim_type="FACT",
        evidence_class="CONTRADICTING", reliability=0.8, freshness=0.9,
        provenance=source, evidence_layer="L2")
    store.append("raw_evidence", ev)
    return evidence_id


def check(store: ArchStore, decision: dict, halt_flag: Path | None = None) -> dict:
    """Evaluate one decision's thesis against the CURRENT evidence layers."""
    ev = _evidence(store)
    aid = decision.get("assessment_id")
    a = next((x for x in store.current("assessment") if x.get("assessment_id") == aid), None)
    triggers: list[dict] = []
    if a is None:
        return {"decision_id": decision.get("decision_id"), "candidate": decision.get("candidate"),
                "triggers": [{"type": "MISSING_ASSESSMENT", "detail": f"assessment '{aid}' not found",
                              "evidence_ids": []}],
                "review_required": True}

    # 1. a supporting item that has been superseded
    for eid in a.get("supporting_evidence", []):
        if ev.get(eid, {}).get("superseded_by"):
            triggers.append({"type": "EVIDENCE_RETRACTED",
                             "detail": f"{eid} superseded by {ev[eid]['superseded_by']}",
                             "evidence_ids": [eid, str(ev[eid]["superseded_by"])]})

    cited_topics = {ev[e].get("topic") for e in a.get("supporting_evidence", []) if e in ev}
    fresh = _new_since(store, a)
    contradicting = [e for e in fresh if e.get("evidence_class") == "CONTRADICTING"]

    # 2. a mechanism step contradicted by newer evidence
    for mid in a.get("mechanisms", []):
        m = next((x for x in store.current("mechanism") if x.get("mechanism_id") == mid), None)
        if not m:
            continue
        for step in m.get("steps", []):
            for eid in step.get("evidence_ids", []):
                topic = ev.get(eid, {}).get("topic")
                hit = [c["evidence_id"] for c in contradicting if c.get("topic") == topic]
                if hit:
                    triggers.append({"type": "MECHANISM_BROKEN",
                                     "detail": f"{mid} step {step.get('step')} contradicted on topic "
                                               f"'{topic}'",
                                     "evidence_ids": list(hit)})

    # 3. the factor that carried the thesis is contradicted on a topic it relied on
    for e in contradicting:
        if e.get("topic") in cited_topics:
            triggers.append({"type": "FACTOR_REVERSED",
                             "detail": f"CONTRADICTING evidence on topic '{e.get('topic')}' after entry",
                             "evidence_ids": [e["evidence_id"]]})

    # 4. an explicitly recorded assumption failure
    for e in fresh:
        if e.get("topic") == "assumption_failure":
            matched = [x for x in a.get("assumptions", []) if x and x[:24] in str(e.get("claim", ""))]
            if matched or not a.get("assumptions"):
                triggers.append({"type": "ASSUMPTION_FAILED",
                                 "detail": str(e.get("claim"))[:120],
                                 "evidence_ids": [e["evidence_id"]]})

    # 5. a dependency (an evidence id) that is gone
    for dep in a.get("dependencies", []):
        if dep in ev and ev[dep].get("superseded_by"):
            triggers.append({"type": "DEPENDENCY_FAILED", "detail": f"dependency {dep} superseded",
                             "evidence_ids": [dep]})

    # 6. the market-level backstop
    flag = halt_flag or (Path(store.root).parent.parent / "gs" / "trading" / "STOP_TRADING.flag")
    if flag.exists():
        triggers.append({"type": "POLICY_HALT", "detail": f"STOP_TRADING flag present at {flag}",
                         "evidence_ids": []})

    return {"decision_id": decision.get("decision_id"), "candidate": decision.get("candidate"),
            "strategy_class": decision.get("strategy_class"), "horizon": decision.get("horizon"),
            "conditions_recorded": list(decision.get("invalidation_conditions", [])),
            "triggers": triggers, "review_required": bool(triggers),
            "note": "a trigger forces a REVIEW (hold/reduce/exit with reasons) — it never places an order"}


def scan(store: ArchStore, halt_flag: Path | None = None) -> dict:
    """Check every TRADE decision currently on record. Long book first (it has no price stop)."""
    out = []
    for d in store.current("decision"):
        if d.get("decision_type") != "TRADE":
            continue
        out.append(check(store, d, halt_flag))
    out.sort(key=lambda r: (r["strategy_class"] != "LONG_TERM", r["candidate"] or ""))
    return {"positions_checked": len(out),
            "review_required": [r["candidate"] for r in out if r["review_required"]],
            "results": out}
