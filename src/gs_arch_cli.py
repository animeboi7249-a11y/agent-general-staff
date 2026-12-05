#!/usr/bin/env python
"""gs_arch_cli.py -- operate the GS Final Architecture layers.

Zero LLM. Every subcommand either validates a contract, writes an append-only record, or reads the
derived index. Nothing here decides anything: decisions are made by the GS pipeline, this is the
substrate that makes them auditable.

  invariants                 run the 18 invariants over the store (exit 1 on any violation)
  counts                     per-layer record counts
  rebuild-index              rebuild gs/arch/arch.db from the JSONL (derived, disposable)
  chain                      verify every layer's hash chain
  record-evidence  JSONFILE  append evidence (validated) from a JSON file or stdin
  record-assessment JSONFILE append an assessment
  record-decision  JSONFILE  append a decision (+ its cohort record, so REJECT stays observable)
  audit DECISION_ID          backward trace: decision -> ... -> outcome with explicit MISSING
  migrate                    import existing gs/trading artefacts into the layers (idempotent)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gs_arch import (
    ArchStore,
    ContractError,
    build_assessment,
    check_all,
    cohort_compute,
    link,
    normalize,
    policy_gate,
    render,
    trace,
)
from gs_arch.audit import render as render_trace

HOME = Path(os.environ.get("HERMES_HOME") or (Path(os.environ.get("LOCALAPPDATA")) / "hermes"))


def _store() -> ArchStore:
    return ArchStore(Path(os.environ.get("GS_ARCH_DIR") or (HOME / "gs" / "arch")))


def _ctx() -> dict:
    return {"jobs_json": str(HOME / "cron" / "jobs.json"),
            "halt_log": str(HOME / "gs" / "trading" / "halt_log.jsonl")}


def _payload(arg: str) -> dict:
    if arg == "-":
        return json.loads(sys.stdin.read())
    return json.loads(Path(arg).read_text(encoding="utf-8"))


def cmd_invariants(a) -> int:
    s = _store()
    res = check_all(s, _ctx())
    s2 = res.pop("_summary")
    for k in sorted(res):
        mark = "FAIL" if res[k] else "ok  "
        print(f"{mark} {k}  ({len(res[k])} violation(s))")
        for v in res[k]:
            print(f"       {v}")
    print(f"\ncheck_all: {s2['checked']} invariants, {s2['violations']} violation(s), "
          f"failing={s2['failing'] or 'none'}")
    return 1 if s2["violations"] else 0


def cmd_counts(a) -> int:
    for k, v in _store().layer_counts().items():
        print(f"{k:22} {v}")
    return 0


def cmd_rebuild(a) -> int:
    print("rebuilt:", _store().rebuild_index())
    return 0


def cmd_chain(a) -> int:
    problems = _store().verify_chain()
    for p in problems:
        print("FAIL", p)
    print(f"chain: {len(problems)} problem(s)")
    return 1 if problems else 0


def _append(layer: str, arg: str) -> int:
    try:
        rec = _store().append(layer, _payload(arg))
    except ContractError as e:
        print(f"REFUSED (contract): {e}")
        return 2
    print(f"appended {layer} hash={rec['hash']}")
    return 0


def cmd_record_evidence(a) -> int:
    return _append(a.layer, a.jsonfile)


def cmd_record_assessment(a) -> int:
    return _append("assessment", a.jsonfile)


def cmd_record_decision(a) -> int:
    """A decision and its cohort record are written together: no decision may be unobservable [s9]."""
    s = _store()
    d = _payload(a.jsonfile)
    try:
        s.append("decision", d)
    except ContractError as e:
        print(f"REFUSED (contract): {e}")
        return 2
    c = {"cohort_id": f"CH-{d['decision_id']}", "candidate_id": d["candidate"],
         "decision_time": d["decided_at"], "decision": d["decision_type"],
         "factor_profile": d.get("factor_profile") or [], "evidence_class": d.get("evidence_class") or "UNKNOWN",
         "candidate_class": d.get("candidate_class") or "UNCLASSIFIED",
         "policy_version": d["policy_version"], "regime_context": d.get("regime_context") or "UNKNOWN",
         "benchmark_context": d.get("benchmark_context") or "UNKNOWN",
         "horizon": d.get("horizon") or "UNSPECIFIED",
         "strategy_class": d.get("strategy_class") or "UNSPECIFIED",
         "rejection_reason": d.get("why") if d["decision_type"] == "REJECT" else ""}
    try:
        s.append("cohort", c)
    except ContractError as e:
        print(f"REFUSED (cohort contract): {e} -- decision appended, cohort NOT: inspect and repair")
        return 2
    print(f"appended decision {d['decision_id']} + cohort {c['cohort_id']}")
    return 0


def cmd_assess(a) -> int:
    """Run the pipeline for one candidate: normalize -> link -> assessment -> policy gate.

    Writes the assessment (contract-validated) and prints the gate. It does NOT choose a decision —
    the gate only reports whether the standing policy bar is met [s9].
    """
    s = _store()
    rows = [r for layer in ("raw_evidence", "normalized_evidence") for r in s.current(layer)]
    rows = [r for r in rows if r.get("entity") == a.candidate]
    if not rows:
        print(f"no evidence for {a.candidate}: nothing to assess (this is a legal outcome)")
        return 1
    norm, notes = normalize(rows)
    g = link(norm)
    for n in notes:
        print("normalize:", n)
    print(f"graph: {len(g['by_entity'])} entities, {len(g['by_factor'])} factor classes, "
          f"{len(g['by_class'])} evidence classes")
    rt = {"verdict": a.red_team_verdict, "checks": [{"kind": "review", "executed": True}]} \
        if a.red_team_verdict else None
    try:
        assessment = build_assessment(a.candidate, norm, factor_ids=[], mechanism_ids=[],
                                     policy_version=a.policy_version, red_team_result=rt)
    except ContractError as e:
        print(f"REFUSED (contract): {e}")
        return 2
    gate = policy_gate(assessment, norm)
    s.append("assessment", assessment)
    print(render(gate, assessment))
    return 0


def cmd_assumption_failure(a) -> int:
    """Record an assumption death — the sanctioned producer for the ASSUMPTION_FAILED exit trigger."""
    from gs_arch.exits import record_assumption_failure
    eid = record_assumption_failure(
        _store(), evidence_id=a.id, entity=a.entity, assumption=a.assumption, claim=a.claim,
        source=a.source, event_time=a.event_time)
    print(f"recorded assumption failure {eid} (entity {a.entity}) — "
          f"any long-book position depending on it now needs a REVIEW")
    return 0


def cmd_revisit(a) -> int:
    """Research revisit triggers: has the world moved enough to re-open a parked question?"""
    from gs_arch.revisit import check, evaluate, render
    if a.count is not None:                       # deterministic check of the threshold itself
        print(render(evaluate(a.count, a.trigger)))
        return 0
    r = check(a.trigger)
    print(render(r))
    if r.get("passing") is not None:
        print(f"  basis: {r['basis']}")
        print(f"  blocked candidates: {r.get('blocked_candidates')} | "
              f"unreadable records: {r.get('unreadable_records')}")
        print(f"  -> {r['action']}")
    return 0


def cmd_budget(a) -> int:
    """Today's entry allowance (PC-11 design A). Exits are never capped."""
    import json

    from gs_arch.order_budget import entry_allowance
    passing = [c.strip() for c in (a.passing or "").split(",") if c.strip()]
    held = [c.strip() for c in (a.held or "").split(",") if c.strip()]
    equity = a.equity
    if equity is None:
        st = HOME / "gs" / "trading" / "last_state.json"
        if st.exists():
            j = json.loads(st.read_text(encoding="utf-8"))
            equity = float((j.get("cash") or {}).get("total_assets") or 0.0)
    if not equity:
        print("no equity figure available (pass --equity) — refusing to guess an allowance")
        return 1
    r = entry_allowance(passing, held, equity=float(equity), exposure_value=float(a.exposure or 0.0))
    print(f"market {a.market} | equity {float(equity):,.0f} | exposure {float(a.exposure or 0):,.0f} "
          f"({(float(a.exposure or 0) / float(equity)) * 100:.1f}%)")
    print(f"  candidates passed both gates : {r['candidates_seen']}")
    print(f"  already held (excluded)      : {r['already_held_excluded'] or 'none'}")
    print(f"  slots left                   : {r['slots_left']}")
    print(f"  unit position (6%)           : {r['unit_position']:,.0f}")
    print(f"  deployable to 60%            : {r['deployable']:,.0f}  -> by capital: {r['by_capital']}")
    print(f"  ENTRY ALLOWANCE TODAY        : {r['allowance']}  (binding: {r['binding_constraint']})")
    print("  EXITS                        : uncapped — never counted, never blocked")
    return 0


def cmd_exits(a) -> int:
    """Long-book thesis invalidation (PC-9): report positions needing REVIEW. Never places an order."""
    from gs_arch.exits import scan
    res = scan(_store())
    if not res["positions_checked"]:
        print("no TRADE decision on record — nothing to review (a legal state)")
        return 0
    print(f"positions checked: {res['positions_checked']}")
    for r in res["results"]:
        mark = "REVIEW_REQUIRED" if r["review_required"] else "thesis intact"
        print(f"  {r['candidate']:<12} {r.get('strategy_class') or '?':<11} "
              f"{r.get('horizon') or '?':<6} {mark}")
        for t in r["triggers"]:
            print(f"      - {t['type']}: {t['detail']}")
    return 1 if res["review_required"] else 0


def cmd_horizons(a) -> int:
    """Two-horizon comparison: what each book must look like in order to LEARN (Commander direction).

    Long-term is not automatically easier to learn from: fewer independent observations per year, so
    the learning gate (n>=3) is paid in time unless the book is broad.
    """
    from gs_arch.cohort import learning_speed
    print(f"{'book':12} {'names':>5} {'hold(m)':>8} {'outcomes/yr':>12} {'months to n=3':>14}")
    for label, months in (("LONG_TERM", 12), ("LONG_TERM", 6), ("SHORT_TERM", 1)):
        for names in (5, 8, 12):
            r = learning_speed(names, months)
            print(f"{label:12} {names:5} {months:8g} {r['observations_per_year']:12} "
                  f"{r['months_to_cohort_n3']:14}")
    res = cohort_compute(_store())
    print("\ncohorts on record (split by horizon):")
    if not res["cohorts"]:
        print("  (none yet — no decision has been recorded)")
    for k, v in res["cohorts"].items():
        print(f"  {k}  n={v['n']} measurable={v['measurable']} level={v['learning_level']}")
    return 0


def cmd_roles(a) -> int:
    """Print the role roster, layer authority and the contract fingerprint (zero LLM)."""
    from gs_arch.roles import contract_fingerprint, coverage, roster_roles
    cov = coverage()
    print(f"contract fingerprint: {contract_fingerprint()}  "
          f"(must NOT move when the roster changes — architecture > agent identity)")
    for r, ps in sorted(roster_roles().items()):
        print(f"  {r:22} {', '.join(sorted(ps)) or 'UNMANNED'}")
    print(f"layers covered: {sum(1 for x in cov['layers'] if x['covered'])}/{len(cov['layers'])}")
    for x in cov["layers"]:
        print(f"  {x['layer']:20} writers={','.join(x['writers']):44} "
              f"holders={','.join(sorted(x['holders'])) or 'NONE'}")
    if cov["unmanned_layers"]:
        print("UNMANNED LAYERS:", cov["unmanned_layers"])
        return 1
    return 0


def cmd_redteam(a) -> int:
    """Carry gs.py redteam events onto the matching assessments (unambiguous links only)."""
    from gs_arch.redteam import link_from_events
    res = link_from_events(_store(), HOME / "gs" / "events.jsonl")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_graph(a) -> int:
    """Build / inspect the derived factor-entity-event graph."""
    from gs_arch.graph import build, neighbours, sanity, save
    s = _store()
    if a.entity:
        print(json.dumps(neighbours(s, a.entity), ensure_ascii=False, indent=2))
        return 0
    g = build(s)
    probs = sanity(g)
    p = save(s)
    print(f"graph: {len(g['nodes'])} nodes, {len(g['edges'])} edges from "
          f"{g['evidence_count']} evidence item(s) -> {p}")
    if probs:
        print(f"sanity: {len(probs)} problem(s)")
        for x in probs[:5]:
            print("  -", x)
        return 1
    print("sanity: clean")
    return 0


def cmd_learning(a) -> int:
    """Mirror gs/events.jsonl's learning events into the policy layer (idempotent, derivation only)."""
    from gs_arch.bridge import policy_version
    from gs_arch.learning import sync_policy_layer
    res = sync_policy_layer(_store(), HOME / "gs" / "events.jsonl", policy_version())
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_cohort(a) -> int:
    """Report cohort metrics. Measurement only — this never promotes a policy [s11]."""
    res = cohort_compute(_store())
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if not res["cohorts"]:
        print("cohort layer is empty — no decision has been recorded yet (a legal state)")
        return 0
    for k, v in res["cohorts"].items():
        b = v["forecast_bias"]
        print(f"{k}")
        print(f"  n={v['n']} measurable={v['measurable']} unknown_share={v['unknown_share']} "
              f"level={v['learning_level']}")
        print(f"  bias: mean={b['mean_alpha']} median={b['median_alpha']} "
              f"(+{b['positive']}/-{b['negative']})")
        print(f"  accepted={v['accepted']} rejected={v['rejected']} "
              f"false_accept={v['false_acceptance']} false_reject={v['false_rejection']}")
        print(f"  counterfactual: {v['counterfactual']}")
        print(f"  eligibility: {v['eligibility']['eligible_for_policy_evidence']} "
              f"{v['eligibility']['blockers'] or ''}")
    print("summary:", res["summary"])
    return 0


def cmd_audit(a) -> int:
    print(render_trace(trace(_store(), a.decision_id)))
    return 0


def cmd_migrate(a) -> int:
    """Import the existing gs/trading artefacts as LAYER-1 evidence (facts), idempotent by id."""
    s = _store()
    have = {e["evidence_id"] for e in s.current("raw_evidence")}
    added = 0
    trading = HOME / "gs" / "trading"

    def ev(eid, source, stype, topic, claim, layer="L1", rel=0.9, fresh=0.5, entity="ACCOUNT"):
        nonlocal added
        if eid in have:
            return
        from gs_arch import Evidence
        source = str(source)
        s.append("raw_evidence", Evidence(
            evidence_id=eid, source=source, source_type=stype, timestamp=_ts(),
            event_time=_today(), entity=str(entity), topic=topic, claim=claim,
            claim_type="FACT", evidence_class="NEUTRAL", reliability=rel, freshness=fresh,
            provenance=source, evidence_layer=layer))
        added += 1

    for f in sorted(trading.glob("smoke_*.json")):
        ev(f"EV-{f.stem}", f, "OBSERVATION", "broker_account_state",
           f"broker read-out captured in {f.name}")
    for f in sorted(trading.glob("daily.jsonl")):
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines()):
            if line.strip():
                rec = json.loads(line)
                ev(f"EV-daily-{rec['date']}-{rec['market']}", "gs/trading/daily.jsonl", "OBSERVATION",
                   f"equity_{rec['market']}", f"{rec['market']} equity {rec['equity']} on {rec['date']}",
                   entity=rec["market"])
    for f in sorted(trading.glob("ir_*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for it in data.get("items", []):
            ev(f"EV-IR-{f.stem}-{it['code']}", f, "API_FACTS_LAYER", "candidate_screen",
               f"{it['code']} screen score {it['score']} pe {it['pe_ttm']} pb {it['pb']}", entity=it["code"])
    print(f"migration: {added} new evidence record(s); layers now {s.layer_counts()}")
    return 0


def _ts() -> str:
    from gs_arch import now_iso
    return now_iso()


def _today() -> str:
    from datetime import datetime
    return datetime.now().astimezone().date().isoformat()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("invariants").set_defaults(fn=cmd_invariants)
    sub.add_parser("counts").set_defaults(fn=cmd_counts)
    sub.add_parser("rebuild-index").set_defaults(fn=cmd_rebuild)
    sub.add_parser("chain").set_defaults(fn=cmd_chain)
    sub.add_parser("migrate").set_defaults(fn=cmd_migrate)
    p = sub.add_parser("record-evidence")
    p.add_argument("jsonfile"); p.add_argument("--layer", default="raw_evidence"); p.set_defaults(fn=cmd_record_evidence)
    p = sub.add_parser("record-assessment"); p.add_argument("jsonfile"); p.set_defaults(fn=cmd_record_assessment)
    p = sub.add_parser("record-decision"); p.add_argument("jsonfile"); p.set_defaults(fn=cmd_record_decision)
    p = sub.add_parser("audit"); p.add_argument("decision_id"); p.set_defaults(fn=cmd_audit)
    p = sub.add_parser("assess")
    p.add_argument("--candidate", required=True)
    p.add_argument("--policy-version", default="futu_sim_policy v1")
    p.add_argument("--red-team-verdict", default="")
    p.set_defaults(fn=cmd_assess)
    p = sub.add_parser("cohort")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_cohort)
    sub.add_parser("learning").set_defaults(fn=cmd_learning)
    sub.add_parser("redteam").set_defaults(fn=cmd_redteam)
    sub.add_parser("roles").set_defaults(fn=cmd_roles)
    sub.add_parser("horizons").set_defaults(fn=cmd_horizons)
    sub.add_parser("exits").set_defaults(fn=cmd_exits)
    b = sub.add_parser("budget")
    b.add_argument("--market", default="US")
    b.add_argument("--passing", default="")
    b.add_argument("--held", default="")
    b.add_argument("--equity", type=float, default=None)
    b.add_argument("--exposure", type=float, default=0.0)
    b.set_defaults(fn=cmd_budget)
    r = sub.add_parser("revisit")
    r.add_argument("--trigger", default="QUBO_GPU")
    r.add_argument("--count", type=int, default=None)
    r.set_defaults(fn=cmd_revisit)
    af = sub.add_parser("assumption-failure")
    af.add_argument("--id", required=True)
    af.add_argument("--entity", required=True)
    af.add_argument("--assumption", required=True)
    af.add_argument("--claim", required=True)
    af.add_argument("--source", required=True)
    af.add_argument("--event-time", default="")
    af.set_defaults(fn=cmd_assumption_failure)
    p = sub.add_parser("graph")
    p.add_argument("--entity", default="")
    p.set_defaults(fn=cmd_graph)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
