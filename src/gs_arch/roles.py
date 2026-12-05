"""Functional roles and their authority over the data layers [s24].

    "Agents 必須有明確 functional role ... Agent 可以增減, 但 underlying contracts 不可以因 agent
     增減而消失. 即: architecture > agent identity."

So this module encodes the ARCHITECTURE side — which role may write which layer — and keeps the AGENT
side (which profile currently fills a role) as a separate, replaceable roster. Losing an agent leaves a
NAMED unmanned layer; it never silently removes a contract or widens someone else's authority.

Two rules carry real weight:
  * AUDITOR writes NOTHING (it recomputes from RAW and raises objections). An auditor that can write
    the thing it audits is not an auditor.
  * EXECUTION_GUARD is the ONLY writer of the execution/outcome layers: those layers record what the
    broker did, and no other role may assert it.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json

from .enums import DataLayer, Role

# layer -> roles allowed to append to it
LAYER_WRITERS: dict[str, tuple] = {
    DataLayer.RAW_EVIDENCE.value: (Role.INTELLIGENCE_CONSUMER.value, Role.ASSESSOR.value),
    DataLayer.NORMALIZED_EVIDENCE.value: (Role.ASSESSOR.value,),
    "factor": (Role.ASSESSOR.value,),
    "mechanism": (Role.ASSESSOR.value,),
    DataLayer.ASSESSMENT.value: (Role.ASSESSOR.value, Role.RED_TEAM.value),
    DataLayer.DECISION.value: (Role.ASSESSOR.value,),
    DataLayer.EXECUTION.value: (Role.EXECUTION_GUARD.value,),
    DataLayer.OUTCOME.value: (Role.EXECUTION_GUARD.value,),
    DataLayer.COHORT.value: (Role.ASSESSOR.value, Role.LEARNING_ANALYST.value),
    DataLayer.POLICY.value: (Role.LEARNING_ANALYST.value,),
}

# The current roster. REPLACEABLE: this is the only part that names an agent.
ROSTER: dict[str, tuple] = {
    "gs-1-cos": (Role.INTELLIGENCE_CONSUMER.value,),
    "gs-2-plans": (Role.ASSESSOR.value,),
    "gs-3-ops": (Role.EXECUTION_GUARD.value,),
    "gs-4-control": (Role.AUDITOR.value,),
    "gs-5-lessons": (Role.LEARNING_ANALYST.value,),
    "gs-6-capability": (Role.LEARNING_ANALYST.value,),
    "gs-7-requirements": (Role.INTELLIGENCE_CONSUMER.value,),
    "gs-r": (Role.RED_TEAM.value,),
    "main": (Role.INTELLIGENCE_CONSUMER.value, Role.ASSESSOR.value, Role.RED_TEAM.value,
             Role.EXECUTION_GUARD.value, Role.AUDITOR.value, Role.LEARNING_ANALYST.value),
}


def can_write(role: str, layer: str) -> tuple[bool, str]:
    """Authorisation, as a function. Refuses with a reason, never warns."""
    allowed = LAYER_WRITERS.get(layer)
    if allowed is None:
        return False, f"unknown layer '{layer}'"
    if role not in allowed:
        return False, (f"role {role} may not write '{layer}' "
                       f"(writers: {', '.join(allowed) or 'NONE'})")
    return True, "ok"


def roster_roles(roster: dict | None = None) -> dict:
    """role -> [profiles] for the given (or current) roster."""
    out: dict = {r.value: [] for r in Role}
    for profile, roles in (roster or ROSTER).items():
        for r in roles:
            out.setdefault(r, []).append(profile)
    return out


def coverage(roster: dict | None = None) -> dict:
    """Which layers are covered, and which are UNMANNED. A gap is named, never silent."""
    by_role = roster_roles(roster)
    unmanned_layers, layers = [], []
    for layer, writers in sorted(LAYER_WRITERS.items()):
        holders = sorted({p for w in writers for p in by_role.get(w, [])})
        layers.append({"layer": layer, "writers": list(writers), "holders": holders,
                       "covered": bool(holders)})
        if not holders:
            unmanned_layers.append(layer)
    unmanned_roles = sorted(r for r, ps in by_role.items() if not ps)
    covered_only_by_main = [l["layer"] for l in layers
                            if l["holders"] and l["holders"] == ["main"]]
    return {"layers": layers,
            "unmanned_layers": unmanned_layers,
            "unmanned_roles": unmanned_roles,
            "single_threaded_by_main": covered_only_by_main}


def contract_fingerprint() -> str:
    """A hash of the FROZEN contract shapes (field names + types per object).

    This is how "architecture > agent identity" is demonstrated mechanically: change the roster and
    this value must not move. If it moves, an agent change altered a contract.
    """
    from . import contracts as C

    shape = {}
    for name, obj in sorted(vars(C).items()):
        if dataclasses.is_dataclass(obj) and isinstance(obj, type):
            shape[name] = [(f.name, f.type) for f in dataclasses.fields(obj)]
    return hashlib.sha256(
        json.dumps({k: [list(x) for x in v] for k, v in shape.items()},
                   sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]
