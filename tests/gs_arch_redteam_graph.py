#!/usr/bin/env python3
# cql-regression: gs-arch-redteam-graph H1
"""fixture: gs-arch-redteam-graph — red-team results must attach to the RIGHT assessment, and the
factor/entity graph must never contain anything that does not trace to evidence.

Mandate s8 (red team is a pipeline stage) and s2 (factor/entity/event graph).

Teeth: an ambiguous subject (two candidate codes) must be reported UNLINKED, never attached to a guess;
a node or edge without evidence makes graph.sanity() fail.

Isolated store; the real gs/arch and gs/events.jsonl are never touched.
Run: python tests/gs_arch_redteam_graph.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch import ArchStore, Assessment, Evidence
from gs_arch.graph import build, neighbours, sanity, save
from gs_arch.invariants import check_all
from gs_arch.redteam import attach, link_from_events

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def seed(store: ArchStore) -> None:
    for eid, ent, cls, topic in (("EV-1", "HK.00914", "SUPPORTING", "export_restriction"),
                                 ("EV-2", "HK.00914", "CONTRADICTING", "competitor_capacity"),
                                 ("EV-3", "HK.00688", "SUPPORTING", "tariff")):
        store.append("raw_evidence", Evidence(
            evidence_id=eid, source=f"https://x.gov/{eid}", source_type="OFFICIAL_STATEMENT",
            timestamp="2026-09-20T21:00:00+09:00", event_time="2026-09-20T09:00:00+09:00",
            entity=ent, topic=topic, claim=f"claim {eid}", claim_type="FACT",
            evidence_class=cls, reliability=0.8, freshness=0.9,
            provenance=f"https://x.gov/{eid}", evidence_layer="L2"))
    for aid, cand, ev in (("A-1", "HK.00914", "EV-1"), ("A-2", "HK.00688", "EV-3")):
        store.append("assessment", Assessment(
            assessment_id=aid, candidate=cand, created_at="2026-09-20T21:05:00+09:00",
            policy_version="futu_sim_policy v1", supporting_evidence=[ev],
            unknowns=["x"], contradiction_search={"queries": ["q"], "performed_at":
                                                   "2026-09-20T21:04:00+09:00"}))


def events_file(tmp: Path) -> Path:
    rows = [
        {"kind": "redteam_attack", "payload": {"claim_id": "GSR-C9", "claim_type": "F", "verdict": "WEAKENED",
                                               "subject": "GS claim about HK.00914 evidence quality",
                                               "original_confidence": 0.8,
                                               "adjusted_confidence": 0.4, "by": "GS-R"}},
        {"kind": "redteam_attack", "payload": {"claim_id": "GSR-C10", "claim_type": "F", "verdict": "UNTESTED",
                                               "subject": "claim spanning HK.00914 and HK.00688",
                                               "original_confidence": 0.7, "by": "GS-R"}},
        {"kind": "redteam_attack", "payload": {"claim_id": "GSR-C11", "claim_type": "F", "verdict": "DEBUNKED",
                                               "subject": "a claim with no ticker at all", "by": "GS-R"}},
    ]
    p = tmp / "events.jsonl"
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return p


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="gs_arch_rt_"))
    arch = ArchStore(tmp / "arch")
    seed(arch)

    # --- manual attach: append-only state change, history preserved ------------------------------
    r = attach(arch, "A-1", {"claim_id": "GSR-X", "verdict": "WEAKENED"}, state="RED_TEAMED")
    check(r["attached"] is True, f"attach failed: {r.get('reason')}")
    check(arch.latest("assessment", "A-1")["assessment_state"] == "RED_TEAMED",
          "attached record did not become the current state")
    check(len(arch.payloads("assessment")) == 3, "attach must APPEND, not mutate (history lost)")
    check(arch.latest("assessment", "A-2")["assessment_state"] == "DRAFT",
          "attaching to A-1 changed A-2")

    # --- auto-link: one candidate -> attach; two candidates -> UNLINKED (never a guess) -----------
    res = link_from_events(arch, events_file(tmp))
    linked = {a["claim_id"] for a in res["attached"]}
    unlinked = {u["claim_id"]: u["reason"] for u in res["unlinked"]}
    check("GSR-C9" in linked, f"C9 should have linked unambiguously: {res}")
    check("GSR-C10" in unlinked, f"C10 (two candidates) must NOT be attached: {res}")
    check("GSR-C11" in unlinked, f"C11 (no code) must NOT be attached: {res}")
    check("ambiguous" in unlinked.get("GSR-C10", ""), f"C10 reason: {unlinked.get('GSR-C10')}")

    # idempotent: a second link run re-attaches nothing
    res2 = link_from_events(arch, events_file(tmp))
    check(not res2["attached"], f"second link run attached again: {res2['attached']}")

    # --- graph: derived, auditable, self-consistent -----------------------------------------------
    g = build(arch)
    check(g["evidence_count"] == 3, f"graph evidence_count={g['evidence_count']}")
    check(sanity(g) == [], f"graph sanity problems: {sanity(g)}")
    nb = neighbours(arch, "HK.00914")
    check(any(n["node"] == "factor_class:REGULATION" for n in nb),
          f"HK.00914 neighbours missing the factor node: {[n['node'] for n in nb]}")
    check(all(n["evidence_ids"] for n in nb), "a neighbour edge with no evidence")

    # teeth: a hand-built node without evidence must fail sanity()
    bad = {"nodes": [{"id": "entity:GHOST", "kind": "entity", "key": "GHOST", "evidence_ids": []}],
           "edges": []}
    check(sanity(bad) != [], "sanity() accepted a node with no evidence")

    # derived file is rebuildable and the chain stays clean
    save(arch, tmp / "graph.json")
    check((tmp / "graph.json").exists(), "graph file was not written")
    check(arch.verify_chain() == [], f"chain problems: {arch.verify_chain()}")

    # the store still satisfies the invariants after the attach
    inv = check_all(arch, {"jobs_json": str(tmp / "none.json"), "halt_log": str(tmp / "none.jsonl")})
    inv.pop("_summary")
    offending = {k: v for k, v in inv.items() if v}
    check(not offending, f"invariants violated: {offending}")

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-arch-redteam-graph: OK — attach is append-only and targeted; ambiguous/unmatched claims "
          "reported UNLINKED; second run idempotent; graph traces every node/edge to evidence; "
          "ghost node rejected by sanity(); chain + 18 invariants clean.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
