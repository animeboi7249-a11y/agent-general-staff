"""Backward audit trace [s22].

    Decision -> Assessment -> Factors -> Mechanisms -> Evidence -> Sources -> Policy -> Execution -> Outcome

A layer that does not exist reports `MISSING` / `UNKNOWN`. Nothing is ever filled in by inference:
the whole point of the trace is that a reader can see which layer is absent instead of being handed a
plausible story.
"""
from __future__ import annotations

from .store import ArchStore

MISSING = "MISSING"
UNKNOWN = "UNKNOWN"


def _miss(what: str) -> dict:
    return {"status": MISSING, "what": what}


def trace(store: ArchStore, decision_id: str) -> dict:
    """Return the full backward chain for one decision, with explicit missing layers."""
    decisions = [d for d in store.current("decision") if d.get("decision_id") == decision_id]
    if not decisions:
        return {"decision": _miss(decision_id), "note": "no such decision in the decision layer"}
    d = decisions[0]

    out: dict = {
        "decision": d,
        "policy": {"policy_version": d.get("policy_version") or UNKNOWN},
        "assessment": _miss(d.get("assessment_id") or "assessment_id not recorded"),
        "factors": [],
        "mechanisms": [],
        "evidence": [],
        "sources": [],
        "execution": [],
        "outcome": [],
    }

    aid = d.get("assessment_id")
    a = [x for x in store.current("assessment") if x.get("assessment_id") == aid]
    if a:
        a = a[0]
        out["assessment"] = a
        fids = set(a.get("factors", []))
        out["factors"] = [f for f in store.current("factor") if f.get("factor_id") in fids] \
            or [_miss("factors referenced but not stored")]
        mids = set(a.get("mechanisms", []))
        out["mechanisms"] = [m for m in store.current("mechanism") if m.get("mechanism_id") in mids] \
            or [_miss("mechanisms referenced but not stored")]

        eids = list(a.get("supporting_evidence", [])) + list(a.get("contradicting_evidence", []))
        for f in out["factors"]:
            eids += f.get("evidence_ids", []) if isinstance(f, dict) else []
        for m in out["mechanisms"]:
            if isinstance(m, dict):
                for s in m.get("steps", []):
                    eids += s.get("evidence_ids", [])
        seen, evs = set(), []
        for layer in ("raw_evidence", "normalized_evidence"):
            for e in store.current(layer):
                if e.get("evidence_id") in set(eids) and e["evidence_id"] not in seen:
                    seen.add(e["evidence_id"])
                    evs.append(e)
        out["evidence"] = evs or ([_miss("evidence referenced but not stored")] if eids else [])
        out["sources"] = [{"evidence_id": e["evidence_id"], "source": e["source"],
                           "source_type": e["source_type"], "provenance": e["provenance"],
                           "event_time": e["event_time"]} for e in evs]

    # execution + outcome hang off the candidate's episode(s)
    episode_ids = {i.get("episode_id") for i in store.current("execution")
                   if i.get("symbol") == d.get("candidate") or i.get("intent_id") == d.get("intent_id")}
    if episode_ids:
        out["execution"] = [i for i in store.current("execution") if i.get("episode_id") in episode_ids] \
            or [_miss("execution intents referenced but not stored")]
        out["outcome"] = [r for r in store.current("outcome") if r.get("episode_id") in episode_ids] \
            or [_miss("execution results")]
    else:
        out["execution"] = [_miss("no execution intent for this decision")]
        out["outcome"] = [_miss("no outcome")]
    return out


def render(trace_result: dict) -> str:
    """Plain-text rendering of a trace, keeping MISSING/UNKNOWN visible."""
    d = trace_result.get("decision", {})
    lines = []
    if d.get("status") == MISSING:
        return f"DECISION {trace_result.get('note')}"
    lines.append(f"DECISION   {d.get('decision_id')}  type={d.get('decision_type')}  "
                 f"policy={trace_result['policy']['policy_version']}")
    a = trace_result.get("assessment", {})
    lines.append(f"ASSESSMENT {a.get('assessment_id', MISSING)}  state={a.get('assessment_state', MISSING)}  "
                 f"confidence={a.get('confidence', MISSING)}")
    lines.append(f"  factors    : {len(trace_result.get('factors') or [])}")
    lines.append(f"  mechanisms : {len(trace_result.get('mechanisms') or [])}")
    lines.append(f"  evidence   : {len(trace_result.get('evidence') or [])}")
    for s in trace_result.get("sources") or []:
        lines.append(f"    - {s['evidence_id']}  {s['source_type']}  {s['provenance'][:60]}")
    ex = trace_result.get("execution") or []
    oc = trace_result.get("outcome") or []
    lines.append(f"EXECUTION  {ex[0].get('intent_id', MISSING) if ex and isinstance(ex[0], dict) else MISSING}")
    lines.append(f"OUTCOME    {oc[0].get('state', MISSING) if oc and isinstance(oc[0], dict) else MISSING}")
    return "\n".join(lines)
