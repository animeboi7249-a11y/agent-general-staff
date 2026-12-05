"""Revisit triggers — mechanical reminders so a decision does not decay into a slogan.

Commander approved 2026-09-20: turn "re-evaluate GPU/QUBO when there are enough candidates" into a
check that runs by itself, instead of a hope that someone remembers.

This is a RESEARCH revisit trigger. It is NOT a trading policy threshold: it gates no order, blocks
nothing, and changes no risk limit. The number 40 comes from a measurement, not a preference —
see reports/QUBO_GPU_BENCHMARK_2026-09-21.md:
  * exact enumeration dies at N=40 (tried to allocate 40 TiB for 2**40 samples)
  * at N=16 CPU exact solves in 0.08 s with a provable optimum, so GPU buys nothing there
  * on the real portfolio shape (21 binaries) GPU SB was 0.18% off and 26x faster — i.e. only the
    wall-clock differs until the instance becomes genuinely hard
So the honest trigger is "candidates large enough that exact solving stops being free", not "we
bought a GPU so let's use it".
"""
from __future__ import annotations

import os
from pathlib import Path

# trigger name -> (threshold, measured basis)
REVISIT_TRIGGERS = {
    "QUBO_GPU": {
        "threshold": 40,
        "measured": "2026-09-21",
        "basis": "exact enumeration fails at N=40 (40 TiB / 2**40 samples); at N=16 CPU exact is 0.08s "
                 "with a provable optimum, and GPU SB on the real 21-binary portfolio shape was 0.18% "
                 "off the optimum — so GPU only earns its place once the instance is genuinely hard",
        "kind": "RESEARCH_REVISIT",
        "note": "not a policy threshold: gates no order and changes no risk limit",
    },
}


def store_root() -> Path:
    """Same resolution order as the rest of the architecture: GS_ARCH_DIR -> HERMES_HOME -> LOCALAPPDATA."""
    env = os.environ.get("GS_ARCH_DIR")
    if env:
        return Path(env)
    home = os.environ.get("HERMES_HOME") or (Path(os.environ.get("LOCALAPPDATA", ".")) / "hermes")
    return Path(home) / "gs" / "arch"


def evaluate(passing_count: int, trigger: str = "QUBO_GPU") -> dict:
    """Pure threshold logic — the part that must be exactly right, and cheap to pin in a test."""
    t = REVISIT_TRIGGERS[trigger]
    met = passing_count >= t["threshold"]
    return {"trigger": trigger, "kind": t["kind"], "passing": passing_count,
            "threshold": t["threshold"], "met": met,
            "detail": (f"{passing_count} candidate(s) passed the evidence + policy gate; "
                       f"revisit fires at {t['threshold']}"),
            "action": ("REVISIT DUE — re-run the QUBO/GPU benchmark with the real candidate set"
                       if met else "no action — below the measured crossover"),
            "basis": t["basis"], "note": t["note"], "measured": t["measured"]}


def _passing_candidates(store) -> tuple:
    """Candidates that pass the STANDING gate: a current assessment whose policy_gate has no blockers.

    Counted by re-running the real gate, never by re-implementing it — one source of truth."""
    from gs_arch.contracts import Assessment
    from gs_arch.pipeline import policy_gate

    rows = store.current("raw_evidence") + store.current("normalized_evidence")
    passing, blocked, unreadable = set(), set(), 0
    for rec in store.current("assessment"):
        try:
            a = Assessment(**rec)
        except Exception:  # noqa: BLE001 — a malformed record must count as UNREADABLE, never as passing
            unreadable += 1
            continue
        gate = policy_gate(a, rows)
        (blocked if gate["blockers"] else passing).add(a.candidate)
    return passing, blocked, unreadable


def check(trigger: str = "QUBO_GPU") -> dict:
    """Live count from the store. Fail-soft: an unreadable store is reported, never treated as zero."""
    try:
        from gs_arch.store import ArchStore
        store = ArchStore(store_root())
        passing, blocked, unreadable = _passing_candidates(store)
    except Exception as e:  # noqa: BLE001 — fail-soft by design: report UNKNOWN, never a false "clear"
        return {"trigger": trigger, "unavailable": f"{type(e).__name__}: {e}",
                "met": None, "passing": None,
                "detail": "arch store unreadable — trigger state UNKNOWN (not assumed clear)"}
    out = evaluate(len(passing), trigger)
    out["blocked_candidates"] = len(blocked)
    out["unreadable_records"] = unreadable
    return out


def render(r: dict) -> str:
    if r.get("passing") is None:
        return f"revisit[{r['trigger']}]: UNKNOWN — {r.get('unavailable')}"
    mark = "REVISIT DUE" if r["met"] else "not met"
    return (f"revisit[{r['trigger']}]: {mark} — {r['passing']}/{r['threshold']} candidates passed the "
            f"gate ({r['kind']}; {r['note']})")
