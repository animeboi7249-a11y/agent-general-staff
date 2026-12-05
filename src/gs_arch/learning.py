"""Learning ladder -> the arch policy layer [s11-s13].

`gs/events.jsonl` stays the institution's audit record. This module derives a STRUCTURED policy view
from it so cohorts can be sliced by class and a policy change can be traced. It is a pure derivation:

    freeze  -> a recorded decision with a NUMERIC expectation (an unmeasurable one is refused upstream)
    outcome -> a measured result (alpha recomputed from RAW bars, with a source)
    promote -> a claim that the policy changed; carried as CANDIDATE unless the gate's own evidence
               (cohort n, win/loss mix, out-of-sample, rollback, measurable change) is present

The level is DERIVED, and it is clamped DOWN when the evidence does not support it — a mirror that can
only overstate is worse than no mirror. A refused promotion keeps its blockers in the record.
"""
from __future__ import annotations

import json
from pathlib import Path

from .contracts import ContractError, PolicyRecord
from .store import ArchStore

LEVELS = ("OBSERVATION", "PATTERN", "POLICY_EVIDENCE", "POLICY_REVIEW", "POLICY_CHANGE")


def _load_events(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def derive(events: list[dict], policy_version: str) -> list[PolicyRecord]:
    """Derive one PolicyRecord per policy id found in the event stream. Deterministic."""
    policies: dict = {}
    for e in events:
        if e.get("kind") not in ("freeze", "outcome", "promote", "demote"):
            continue
        p = e.get("payload") or {}
        pid = p.get("policy") or p.get("policy_id") or "UNSPECIFIED"
        rec = policies.setdefault(pid, {"freeze": 0, "outcomes": [], "promote": None, "demote": None,
                                        "task_class": "", "review_date": "", "delta": None,
                                        "measurable_change": "", "oos": False})
        k = e.get("kind")
        if k == "freeze":
            rec["freeze"] += 1
            rec["task_class"] = p.get("task_class") or rec["task_class"]
        elif k == "outcome":
            rec["outcomes"].append(p)
        elif k == "promote":
            rec["promote"] = p
            rec["delta"] = p.get("changed") or ""
            rec["measurable_change"] = p.get("changed") or ""
            rec["review_date"] = p.get("review_date") or ""
            rec["oos"] = bool(p.get("oos"))
        elif k == "demote":
            rec["demote"] = p
            rec["review_date"] = p.get("review_date") or rec["review_date"]

    out: list[PolicyRecord] = []
    for pid, r in sorted(policies.items()):
        alphas = []
        for o in r["outcomes"]:
            a = str(o.get("actual") or "")
            for tok in a.replace("%", " ").replace("=", " ").split():
                try:
                    alphas.append(float(tok))
                except ValueError:
                    pass
        n = len(r["outcomes"])
        mixed = (any(a > 0 for a in alphas) and any(a < 0 for a in alphas)) if alphas else False

        level = "OBSERVATION"
        if n >= 1:
            level = "PATTERN"
        if n >= 3 and mixed:
            level = "POLICY_EVIDENCE"
        promotion = "NONE"
        if r["demote"]:
            promotion = "DEMOTED"
        elif r["promote"]:
            promotion = "PROMOTED"
        kwargs = {
            "policy_id": pid, "current_policy_version": policy_version,
            "task_class": r["task_class"] or "UNKNOWN", "learning_level": level,
            "cohort_key": {"policy_id": pid, "task_class": r["task_class"] or "UNKNOWN"},
            "cohort_n": n, "win_loss_mix": mixed,
            "counterfactual": str(r["promote"].get("changed") if r["promote"] else ""),
            "out_of_sample": bool(r["oos"]),
            "validation_result": (r["promote"] or {}).get("changed", ""),
            "promotion_state": promotion, "rollback_state": "demote" if r["demote"] else "",
            "review_date": r["review_date"], "measurable_change": r["measurable_change"],
            "recorded_at": (r["outcomes"][-1].get("ts") if r["outcomes"] else "") or ""}
        # The contract validates on CONSTRUCTION, so a refused claim is caught here — and the record is
        # then written at the HONEST level with the refusal kept in `validation_result`. A mirror that
        # can only overstate is worse than no mirror.
        try:
            out.append(PolicyRecord(**kwargs))
        except ContractError as e:
            kwargs["promotion_state"] = "CANDIDATE" if promotion == "PROMOTED" else promotion
            kwargs["validation_result"] = f"REFUSED: {e}"
            try:
                out.append(PolicyRecord(**kwargs))
            except ContractError as e2:
                kwargs["learning_level"] = "PATTERN"          # clamp: the evidence does not reach it
                kwargs["validation_result"] = f"REFUSED: {e} | {e2}"
                out.append(PolicyRecord(**kwargs))
    return out


def sync_policy_layer(arch: ArchStore, gs_events_path: Path, policy_version: str) -> dict:
    """Append a policy record whenever the DERIVED state differs from the current one.

    Append-only, but not append-once: if a later cohort promotes P-17 from PATTERN to
    POLICY_EVIDENCE, the new state must be recorded. A mirror that freezes at the first write would
    report a stale ladder for ever.
    """
    rows = derive(_load_events(gs_events_path), policy_version)
    cur = {p["policy_id"]: p for p in arch.current("policy")}
    added = unchanged = 0
    for r in rows:
        prev = cur.get(r.policy_id)
        if prev is not None and all(prev.get(k) == v for k, v in r.to_dict().items()):
            unchanged += 1
            continue
        arch.append("policy", r)
        added += 1
    return {"derived": len(rows), "added": added, "unchanged": unchanged,
            "levels": {r.policy_id: r.learning_level for r in rows},
            "promotions": {r.policy_id: r.promotion_state for r in rows}}
