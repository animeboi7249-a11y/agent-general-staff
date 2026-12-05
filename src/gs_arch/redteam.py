"""Red team -> assessment layer [s8, s24].

`gs.py redteam` writes `redteam_attack` events into `gs/events.jsonl` (the institution's audit record).
This module carries those results ONTO the assessment, because "ASSESSMENT -> RED TEAM ->
RECONCILIATION -> FINAL ASSESSMENT" is a pipeline, not an attachment [s8].

Two rules keep it honest:
  * the store is append-only, so attaching is a NEW assessment record with the same id and a later
    state — never a mutation of history;
  * automatic linking is done ONLY when the event names exactly one stored candidate. Anything
    ambiguous or unmatched is reported as UNLINKED for a human/GS decision. A guessed link would
    silently attach a red-team verdict to the wrong thesis.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .contracts import Assessment, ContractError
from .store import ArchStore

CODE_RE = re.compile(r"\b(?:HK|US)\.[A-Z0-9]{1,6}\b")
STATES_ALLOWED = ("RED_TEAMED", "RECONCILED", "FINAL")


def _events(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def attach(arch: ArchStore, assessment_id: str, red_team_result: dict,
           state: str = "RED_TEAMED") -> dict:
    """Append an updated assessment record carrying the red-team result."""
    if state not in STATES_ALLOWED:
        return {"attached": False, "reason": f"state '{state}' not in {STATES_ALLOWED}"}
    cur = arch.latest("assessment", assessment_id)
    if not cur:
        return {"attached": False, "reason": f"no assessment '{assessment_id}' in the store"}
    upd = dict(cur)
    upd["red_team_result"] = red_team_result
    upd["assessment_state"] = state
    # FINAL carries obligations (contradiction search + stated unknowns); the contract enforces them
    # and a refusal is reported, never forced.
    try:
        arch.append("assessment", Assessment(**upd))
    except ContractError as e:
        return {"attached": False, "reason": f"contract refused the {state} record: {e}"}
    return {"attached": True, "assessment_id": assessment_id, "state": state,
            "verdict": red_team_result.get("verdict")}


def link_from_events(arch: ArchStore, gs_events_path: Path, state: str = "RED_TEAMED") -> dict:
    """Link redteam_attack events to assessments by exactly one candidate code. Never guesses."""
    cands = {a["candidate"]: a["assessment_id"] for a in arch.current("assessment")}
    attached, unlinked = [], []
    seen_claims = {a.get("red_team_result", {}).get("claim_id")
                   for a in arch.current("assessment") if a.get("red_team_result")}
    for e in _events(gs_events_path):
        if e.get("kind") != "redteam_attack":
            continue
        p = e.get("payload") or {}
        cid = p.get("claim_id") or "?"
        if cid in seen_claims:
            continue                                   # already attached; append-only, no duplicates
        codes = set(CODE_RE.findall(str(p.get("subject") or "")))
        hits = [cands[c] for c in codes if c in cands]
        if len(hits) != 1:
            unlinked.append({"claim_id": cid, "codes": sorted(codes),
                             "reason": "no candidate code" if not codes else
                                       ("no matching assessment" if not hits else "ambiguous: >1 candidate")})
            continue
        rt = {"claim_id": cid, "claim_type": p.get("claim_type"), "subject": p.get("subject"),
              "verdict": p.get("verdict"), "original_confidence": p.get("original_confidence"),
              "adjusted_confidence": p.get("adjusted_confidence"),
              "checks": p.get("checks") or [], "by": p.get("by"),
              "source": "gs.py redteam -> gs/events.jsonl"}
        res = attach(arch, hits[0], rt, state=state)
        row = {"claim_id": cid, **res}
        (attached if res.get("attached") else unlinked).append(row)
    return {"attached": attached, "unlinked": unlinked,
            "note": "an unlinked red-team result is a GAP to report, never a verdict to invent"}
