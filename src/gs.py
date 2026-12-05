#!/usr/bin/env python
"""gs.py -- General Staff institutional store (v1.1-v1.4 design enforcement).

WHAT THIS IS
    The mechanical half of the GS reform: an append-only, hash-chained event log
    plus guarded state transitions. It is the ONE script the design asked for
    (zero new agents, zero new resident processes).

ENFORCED RULES (each one is a refusal, not a warning)
    R1  every event appends to a hash chain  -> silent edits become visible
    R2  illegal mission transitions are refused (guard table below)
    R3  COMPLETED requires a verify record with result=PASS        (no fake DONE)
    R4  COMPLETED is refused while any material objection is unanswered
    R5  ACCEPTing an objection requires >=1 changed attribute      (anti-theatre:
        "material_change" must be a measurable attribute, never re-wording)
    R6  all-reject with at least one evidence-backed objection => DEBATE_THEATRE_SUSPECTED
    R7  an accepted objection that later disappears => OBJECTION_REVERTED
    R8  fingerprints auto-count: the 2nd occurrence prints REPEATED
    R9  WAITING needs (on, eta); BLOCKED needs (blocker, next, owner); FAILED needs cause;
        T3/T4 need an approval record before AUTHORIZED

USAGE
    gs.py init
    gs.py new --id M-001 --intent ... --objective ... --end-state ... --tier T2 \
              --authority R1 --success "..." --evidence "..." --schwerpunkt "..." [--parent M-000]
    gs.py order --id M-001 --purpose ... --end-state ... --authority ... --reporting ... --escalation ...
    gs.py state --id M-001 --to ACTIVE [--reason ...] [--on X --eta ...] [--blocker ... --next ... --owner ...]
                 [--cause ...] [--approval commander|cos]
    gs.py objection --mission M-001 --oid O-001 --by GS-4 --type MISSING_EVIDENCE --text ... [--evidence ref1,ref2]
    gs.py respond   --mission M-001 --oid O-001 --by GS-2 --response ACCEPT --reason-type MISSING_EVIDENCE \
                    [--changed risk,evidence_refs] [--note ...]
    gs.py verify    --mission M-001 --by GS-4 --result PASS --raw-inputs a.pdf,b.json \
                    --recomputed pages=3,expected=16 [--context-exposed false] [--note ...]
    gs.py aar       --mission M-001 --expected ... --observed ... --delta ... --cause ... \
                    [--failed-assumption ...] [--evidence ...] [--lesson ...] [--capability ...] [--doctrine ...]
    gs.py fingerprint --fp silent-failure --subsystem subsystem-x --root-cause-type monitoring-removed [--evidence path]
    gs.py cap  --id codex-small-fix --task-class new_script_from_spec --result pass [--spec-defect no]
    gs.py gap  --id G-001 --missing "..." --evidence "..." [--frequency ...] [--workaround-cost ...]
    gs.py status
    gs.py check
    gs.py log [--mission M-001]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
HOME = HERE.parent
GS = Path(os.environ.get("GS_DIR", HOME / "gs"))
EVENTS = GS / "events.jsonl"
JST = timezone(timedelta(hours=9))

STATES = ["PLANNED", "AUTHORIZED", "FORMING", "ACTIVE", "WAITING", "BLOCKED",
          "VERIFYING", "COMPLETED", "FAILED", "PAUSED", "KILLED"]

# guard table: target state -> required fields on the event
GUARDS = {
    "AUTHORIZED": ["approval_or_auto"],
    "FORMING": [],
    "ACTIVE": ["order", "executor"],
    "VERIFYING": ["evidence"],
    "COMPLETED": ["verify_pass", "no_open_objections"],
    "FAILED": ["cause"],
    "WAITING": ["on", "eta"],
    "BLOCKED": ["blocker", "next", "owner"],
    "PAUSED": ["reason"],
    "KILLED": ["reason"],
    "PLANNED": [],
}

OBJECTION_TYPES = {"FACTUAL_ERROR", "MISSING_EVIDENCE", "INVALID_ASSUMPTION", "AUTHORITY_CONFLICT",
                   "RISK", "ALTERNATIVE_EXPLANATION", "TECHNICAL_FAILURE", "UNKNOWN"}
RESPONSES = {"ACCEPT", "REJECT_WITH_REASON", "DEFER", "ESCALATE"}
TERMINAL_OK = {"COMPLETED", "FAILED", "KILLED"}


def now() -> str:
    return datetime.now(JST).strftime("%Y-%m-%dT%H:%M:%S")


def die(msg: str, code: int = 2):
    print("REFUSED: " + msg, file=sys.stderr)
    raise SystemExit(code)


def read_events(verbose: bool = False):
    """Yield events; count malformed lines instead of swallowing them (L7)."""
    if not EVENTS.exists():
        return [], 0
    out, bad = [], 0
    with EVENTS.open("r", encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except (json.JSONDecodeError, ValueError):
                bad += 1
                if verbose:
                    print(f"  WARN malformed event line {lineno}", file=sys.stderr)
                continue
            out.append(obj)
    return out, bad


def append(kind: str, payload: dict) -> dict:
    GS.mkdir(parents=True, exist_ok=True)
    events, _ = read_events()
    prev = events[-1]["hash"] if events else "GENESIS"
    body = {"ts": now(), "kind": kind, "payload": payload, "prev": prev}
    blob = json.dumps(body, ensure_ascii=False, sort_keys=True)
    body["hash"] = hashlib.sha256((prev + blob).encode("utf-8")).hexdigest()[:16]
    with EVENTS.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=False) + "\n")
    return body


def chain_ok(events) -> tuple[bool, str]:
    prev = "GENESIS"
    for i, e in enumerate(events, 1):
        if e.get("prev") != prev:
            return False, f"chain break at event {i} (prev mismatch)"
        body = {k: v for k, v in e.items() if k != "hash"}
        blob = json.dumps(body, ensure_ascii=False, sort_keys=True)
        want = hashlib.sha256((prev + blob).encode("utf-8")).hexdigest()[:16]
        if want != e.get("hash"):
            return False, f"hash mismatch at event {i}"
        prev = e["hash"]
    return True, f"{len(events)} events verified"


# ---------------------------------------------------------------- derived state

def derive(events):
    missions, objections = {}, {}
    fingerprints, caps, gaps, aars = {}, {}, {}, {}
    for e in events:
        k, p = e["kind"], e.get("payload", {})
        if k == "mission_new":
            missions[p["id"]] = {"id": p["id"], **p, "state": "PLANNED", "history": [],
                                 "order": None, "verify": None, "approval": None, "executor": None,
                                 "evidence": [], "reverted": [], "open_material": 0}
        elif k == "order" and p.get("id") in missions:
            missions[p["id"]]["order"] = p
        elif k == "transition" and p.get("id") in missions:
            m = missions[p["id"]]
            m["state"] = p["to"]
            m["history"].append((p["to"], p.get("ts", e["ts"]), p.get("reason", "")))
            for f in ("approval", "executor", "on", "eta", "blocker", "next", "owner", "cause", "reason"):
                if p.get(f):
                    m[f] = p[f]
            if p.get("evidence"):
                m["evidence"].append(p["evidence"])
        elif k == "verify" and p.get("mission") in missions:
            missions[p["mission"]]["verify"] = p
        elif k == "objection":
            objections[p["oid"]] = {**p, "status": "OPEN", "response": None, "changed": []}
        elif k == "response" and p.get("oid") in objections:
            o = objections[p["oid"]]
            o["response"] = p
            o["status"] = {"ACCEPT": "ACCEPTED", "REJECT_WITH_REASON": "REJECTED",
                           "DEFER": "DEFERRED", "ESCALATE": "ESCALATED"}.get(p["response"], "OPEN")
            o["changed"] = p.get("changed", [])
        elif k == "fingerprint":
            fp = p["fp"]
            fingerprints.setdefault(fp, {"count": 0, "subsystems": set(), "events": []})
            fingerprints[fp]["count"] += 1
            fingerprints[fp]["subsystems"].add(p.get("subsystem", "?"))
            fingerprints[fp]["events"].append(e["ts"])
        elif k == "capability":
            key = (p.get("id"), p.get("task_class"))
            c = caps.setdefault(key, {"id": p.get("id"), "task_class": p.get("task_class"),
                                      "n": 0, "pass": 0, "fail": 0, "spec_defects": 0})
            c["n"] += 1
            c["pass" if str(p.get("result", "")).upper() == "PASS" else "fail"] += 1
            if str(p.get("spec_defect", "")).lower() == "yes":
                c["spec_defects"] += 1
        elif k == "gap":
            gaps[p["id"]] = {**p, "status": p.get("status", "OPEN")}
        elif k == "aar":
            aars[p.get("mission")] = p

    for o in objections.values():
        m = missions.get(o.get("mission"))
        if not m:
            continue
        if o["status"] in ("OPEN", "DEFERRED"):
            m["open_material"] += 1
        if o["status"] == "ACCEPTED" and o.get("changed"):
            m.setdefault("accepted_changes", []).append((o["oid"], o["changed"]))
    return missions, objections, fingerprints, caps, gaps, aars


def reverted_objections(missions, events):
    """R7: accepted objection whose attribute change is gone at mission end."""
    out = []
    for mid, m in missions.items():
        if m["state"] in TERMINAL_OK:
            for oid, changed in m.get("accepted_changes", []):
                latest = {}
                for e in events:
                    p = e.get("payload", {})
                    if e["kind"] == "verify" and p.get("mission") == mid and p.get("recomputed"):
                        latest.update(p["recomputed"])
                if latest and all(k not in latest for k in changed):
                    out.append((mid, oid, changed))
    return out


# ---------------------------------------------------------------- commands

def cmd_init(_a):
    GS.mkdir(parents=True, exist_ok=True)
    print(f"gs store: {GS}")
    print("events:   " + ("exists" if EVENTS.exists() else "created (empty)"))
    (GS / "README.md").exists() or (GS / "README.md").write_text(
        "# GS store\n\nAppend-only hash-chained event log for the General Staff reform.\n"
        "Single source of truth for mission state and objections.\n"
        "Never edit events.jsonl by hand — append via `scripts/gs.py`.\n", encoding="utf-8")
    return 0


def cmd_new(a):
    for req in ("id", "intent", "objective", "end_state", "tier", "success", "evidence"):
        if not getattr(a, req):
            die(f"--{req.replace('_','-')} is required (Mission Record mandatory fields)")
    events, _ = read_events()
    missions, *_ = derive(events)
    if a.id in missions:
        die(f"mission id {a.id} already exists (state {missions[a.id]['state']}) — pick a new id; "
            "the store is append-only and ids are the primary key")
    append("mission_new", {"id": a.id, "intent": a.intent, "objective": a.objective,
                           "end_state": a.end_state, "tier": a.tier, "authority": a.authority,
                           "success": a.success, "evidence": a.evidence, "schwerpunkt": a.schwerpunkt,
                           "parent": a.parent, "constraints": a.constraints, "status": "PLANNED"})
    print(f"mission {a.id} recorded (PLANNED, tier {a.tier})")
    return 0


def cmd_order(a):
    events, _ = read_events()
    missions, *_ = derive(events)
    if a.id not in missions:
        die(f"mission {a.id} not found")
    append("order", {"id": a.id, "purpose": a.purpose, "end_state": a.end_state, "authority": a.authority,
                     "constraints": a.constraints, "reporting": a.reporting, "escalation": a.escalation,
                     "verification": a.verification, "executor": a.executor})
    print(f"order recorded for {a.id}")
    return 0


def cmd_state(a):
    events, _ = read_events()
    missions, *_ = derive(events)
    m = missions.get(a.id)
    if not m:
        die(f"mission {a.id} not found")
    if a.to not in STATES:
        die(f"unknown state {a.to}; valid: {', '.join(STATES)}")
    if a.to == m["state"]:
        die(f"{a.id} already in {a.to}")

    need = GUARDS[a.to]
    if "approval_or_auto" in need and m.get("tier") in ("T3", "T4"):
        if not a.approval:
            die(f"{a.to} needs --approval commander|cos (tier {m['tier']} is not auto-authorized)")
        append("transition", {"id": a.id, "to": a.to, "approval": a.approval, "reason": a.reason})
        print(f"{a.id} -> {a.to} (approved by {a.approval})")
        return 0
    if "order" in need and not m.get("order"):
        die(f"{a.to} refused: no Mission Order recorded (run gs.py order first)")
    if "evidence" in need and not (a.evidence or m.get("evidence")):
        die(f"{a.to} refused: no evidence artifact referenced")
    if "verify_pass" in need:
        v = m.get("verify")
        if not v or v.get("result") != "PASS":
            die(f"{a.to} refused: no PASS verify record (gs.py verify --result PASS)")
    if "no_open_objections" in need and m.get("open_material"):
        die(f"{a.to} refused: {m['open_material']} objection(s) still unanswered")
    if a.to == "WAITING" and not (a.on and a.eta):
        die("WAITING needs --on <what> and --eta <when>")
    if a.to == "BLOCKED" and not (a.blocker and a.next and a.owner):
        die("BLOCKED needs --blocker --next --owner")
    if a.to == "FAILED" and not a.cause:
        die("FAILED needs --cause")
    if a.to in ("PAUSED", "KILLED") and not a.reason:
        die(f"{a.to} needs --reason")

    payload = {"id": a.id, "to": a.to, "reason": a.reason, "executor": a.executor,
               "evidence": a.evidence, "on": a.on, "eta": a.eta,
               "blocker": a.blocker, "next": a.next, "owner": a.owner, "cause": a.cause}
    append("transition", payload)
    print(f"{a.id} -> {a.to}")
    return 0


def cmd_objection(a):
    if a.type not in OBJECTION_TYPES:
        die(f"type must be one of {', '.join(sorted(OBJECTION_TYPES))}")
    if not a.evidence:
        print("  NOTE: no --evidence refs: this objection will not count toward DEBATE_THEATRE_SUSPECTED",
              file=sys.stderr)
    append("objection", {"mission": a.mission, "oid": a.oid, "by": a.by, "type": a.type,
                         "text": a.text, "evidence": (a.evidence or "").split(",") if a.evidence else []})
    print(f"{a.oid} raised by {a.by} ({a.type}) -- MUST_BE_ANSWERED")
    return 0


def cmd_respond(a):
    if a.response not in RESPONSES:
        die(f"response must be one of {', '.join(sorted(RESPONSES))}")
    events, _ = read_events()
    _m, objections, *_ = derive(events)
    o = objections.get(a.oid)
    if not o:
        die(f"objection {a.oid} not found")
    if o["status"] != "OPEN":
        die(f"{a.oid} already answered ({o['status']})")
    changed = (a.changed or "").split(",") if a.changed else []
    if a.response == "ACCEPT" and not changed:
        die("ACCEPT requires --changed <attribute,...>: material change must be a measurable "
            "attribute (cost|risk|dependencies|tier|evidence_refs), never re-wording")
    if a.response == "REJECT_WITH_REASON" and a.reason_type not in ("EVIDENCE", "AUTHORITY"):
        die("REJECT_WITH_REASON only allowed with --reason-type EVIDENCE|AUTHORITY "
            "(not majority opinion, not time pressure)")
    if a.response == "DEFER" and not (a.owner and a.due):
        die("DEFER requires --owner and --due")
    append("response", {"mission": o["mission"], "oid": a.oid, "by": a.by, "response": a.response,
                        "reason_type": a.reason_type, "changed": changed, "note": a.note,
                        "owner": a.owner, "due": a.due})
    print(f"{a.oid} -> {a.response}" + (f" (changed: {','.join(changed)})" if changed else ""))
    return 0


def cmd_verify(a):
    if a.result not in ("PASS", "FAIL"):
        die("--result must be PASS or FAIL")
    recomputed = {}
    for pair in (a.recomputed or "").split(","):
        if "=" in pair:
            k, v = pair.split("=", 1)
            recomputed[k.strip()] = v.strip()
    if a.result == "PASS" and not recomputed:
        die("PASS requires --recomputed k=v,... : the verifier must recompute from RAW input, "
            "not inherit the executor's conclusion")
    if not a.raw_inputs:
        die("--raw-inputs required: verification must name the RAW artifacts it read")
    append("verify", {"mission": a.mission, "by": a.by, "result": a.result,
                      "raw_inputs": a.raw_inputs.split(","), "recomputed": recomputed,
                      "context_exposed": a.context_exposed, "note": a.note})
    print(f"verify {a.result} recorded for {a.mission}"
          + (" [context_exposed -> downgraded to review]" if a.context_exposed == "true" else ""))
    return 0


def cmd_aar(a):
    append("aar", {k: getattr(a, k) for k in
                   ("mission", "expected", "observed", "delta", "cause", "failed_assumption",
                    "evidence", "lesson", "capability", "doctrine")})
    print(f"AAR recorded for {a.mission}")
    return 0


def cmd_fingerprint(a):
    events, _ = read_events()
    _m, _o, fps, *_ = derive(events)
    prev = fps.get(a.fp, {}).get("count", 0)
    append("fingerprint", {"fp": a.fp, "subsystem": a.subsystem,
                           "root_cause_type": a.root_cause_type, "evidence": a.evidence})
    n = prev + 1
    verdict = "REPEATED (>=2)" if n >= 2 else "first occurrence"
    print(f"fingerprint {a.fp}: occurrence #{n} -- {verdict}")
    return 0


def cmd_cap(a):
    result = str(a.result).strip().upper()
    if result not in ("PASS", "FAIL"):
        die(f"--result must be PASS or FAIL (got {a.result!r}) — a fuzzy result would silently count "
            "as a failure in the capability matrix")
    defect = str(a.spec_defect or "no").strip().lower()
    if defect not in ("yes", "no"):
        die(f"--spec-defect must be yes or no (got {a.spec_defect!r}); put the explanation in --note")
    append("capability", {"id": a.id, "task_class": a.task_class, "result": result,
                          "spec_defect": defect, "note": getattr(a, "note", None)})
    print(f"capability sample recorded: {a.id}/{a.task_class} = {result} (spec_defect={defect})")
    return 0


def cmd_gap(a):
    append("gap", {"id": a.id, "missing": a.missing, "evidence": a.evidence, "frequency": a.frequency,
                   "workaround_cost": a.workaround_cost, "owner": a.owner, "due": a.due,
                   "status": "OPEN" if not a.decision else a.decision})
    print(f"gap {a.id} recorded" + (f" -> {a.decision}" if a.decision else ""))
    return 0


def cmd_status(_a):
    events, bad = read_events(verbose=True)
    missions, objections, fps, caps, gaps, aars = derive(events)
    ok, msg = chain_ok(events)
    by_state = {}
    for m in missions.values():
        by_state[m["state"]] = by_state.get(m["state"], 0) + 1
    print(f"gs store: {GS}   chain: {'OK' if ok else 'BROKEN'} ({msg})"
          + (f"   malformed lines: {bad}" if bad else ""))
    print(f"missions: {len(missions)}  " + "  ".join(f"{k}={v}" for k, v in sorted(by_state.items())))
    open_obj = [o for o in objections.values() if o["status"] in ("OPEN", "DEFERRED")]
    print(f"objections: {len(objections)} (open/deferred: {len(open_obj)})")
    for o in open_obj[:10]:
        print(f"   {o['oid']} [{o['type']}] {o['status']} mission={o.get('mission')}")
    if fps:
        print("fingerprints (>=2 = REPEATED):")
        for fp, d in sorted(fps.items(), key=lambda x: -x[1]["count"]):
            tag = "REPEATED" if d["count"] >= 2 else "single"
            print(f"   {fp}: {d['count']} [{tag}] subsystems={','.join(sorted(d['subsystems']))}")
    if caps:
        print("capability matrix:")
        for c in caps.values():
            print(f"   {c['id']}/{c['task_class']}: n={c['n']} pass={c['pass']} fail={c['fail']}"
                  f" spec_defects={c['spec_defects']}")
    gaps_open = [g for g in gaps.values() if g["status"] == "OPEN"]
    print(f"gaps: {len(gaps)} (open: {len(gaps_open)})")
    print(f"AARs: {len(aars)}")
    # Research revisit triggers (Commander 2026-09-20). Fail-soft: an unreadable store is reported as
    # UNKNOWN, never printed as "clear" — a silent zero would be worse than no line at all.
    try:
        import os as _os
        sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
        from gs_arch.revisit import check as _rv_check
        from gs_arch.revisit import render as _rv_render
        print(_rv_render(_rv_check()))
    except Exception as _e:  # noqa: BLE001 — status must never crash; report unavailable instead
        print(f"revisit: unavailable ({type(_e).__name__}: {_e})")
    return 0


def cmd_check(_a):
    events, bad = read_events(verbose=True)
    missions, objections, *_ = derive(events)
    problems = []
    ok, msg = chain_ok(events)
    if not ok:
        problems.append("chain: " + msg)
    if bad:
        problems.append(f"{bad} malformed event line(s)")
    for m in missions.values():
        if m["state"] == "COMPLETED":
            v = m.get("verify")
            if not v or v.get("result") != "PASS":
                problems.append(f"{m['id']}: COMPLETED without PASS verify")
            if m.get("open_material"):
                problems.append(f"{m['id']}: COMPLETED with {m['open_material']} unanswered objection(s)")
        if m["state"] == "ACTIVE" and not m.get("order"):
            problems.append(f"{m['id']}: ACTIVE without Mission Order")
    for mid, oid, changed in reverted_objections(missions, events):
        problems.append(f"{mid}: OBJECTION_REVERTED ({oid} changed {changed}, not visible in latest verify)")
    for mid, m in missions.items():
        resps = [e["payload"] for e in events if e["kind"] == "response" and e["payload"].get("mission") == mid]
        objs = [o for o in objections.values() if o.get("mission") == mid]
        if objs and resps and len(objs) >= 2:
            rejected = [r for r in resps if r["response"] == "REJECT_WITH_REASON"]
            backed = [o for o in objs if o.get("evidence")]
            if len(rejected) == len(resps) and backed:
                problems.append(f"{mid}: DEBATE_THEATRE_SUSPECTED (all reject, {len(backed)} evidence-backed "
                                f"objection(s)) -> independent challenger + human sampling")
    # --- GS-R gates: a predictive claim ages, and a red-team report must be trustworthy ---
    latest: dict = {}
    for e in events:
        if e["kind"] == "redteam_attack":
            latest[e["payload"].get("claim_id")] = e["payload"]
    today = now()[:10]
    for cid, p in sorted(latest.items()):
        if any(not h for h in (p.get("check_hashes") or [])):
            problems.append(f"{cid}: red-team report has a missing check hash")
        if p.get("claim_type") == "P":
            if not p.get("falsification"):
                problems.append(f"{cid}: type-P claim red-teamed with NO falsification condition")
            rd = p.get("review_date")
            if rd and rd < today and p.get("verdict") != "DEBUNKED":
                problems.append(f"{cid}: DECAY -- type-P claim past review_date {rd} and not "
                                f"revalidated -> treat as WEAKENED (non-stationarity guard)")
    print(f"check: {len(problems)} problem(s)")
    for p in problems:
        print("  - " + p)
    return 1 if problems else 0


def cmd_log(a):
    events, _ = read_events()
    for e in events:
        p = e.get("payload", {})
        if a.mission and p.get("id") != a.mission and p.get("mission") != a.mission:
            continue
        print(f"{e['ts']}  {e['kind']:<12} {json.dumps(p, ensure_ascii=False)[:150]}")
    return 0


# ------------------------------------------------------------------ GS-R red team
# Designed after scripts/intel_dept/int_05_red_team.py: the model proposes CHECKS, never a verdict;
# every check must have EXECUTED (a prose attack is a void report); the verdict is computed here, so
# the LLM cannot talk its way out of a refutation.  Type F = fact/process (refutable now by
# re-derivation); type P = predictive/policy (only a falsification condition + decay can be enforced).
CLAIM_TYPES = {"F", "P"}
CHECK_RESULTS = {"refuted", "corroborated", "inconclusive"}
UNTESTED_CAP = 0.50          # failing to refute never strengthens a claim
WEAKEN_MULT = 0.5            # 1-2 independent refuting source classes
CONFIRM_MULT = 1.05          # gentle corroboration, type F only
CONFIRM_CAP = 0.90
MIN_DEBUNK_CLASSES = 3       # >=3 INDEPENDENT source classes to kill a claim


def rt_engine(claim_type: str, original: float, checks: list,
              falsification: str | None, review_date: str | None) -> dict:
    """Deterministic verdict for one red-team attack. Refusals are the caller's job."""
    refuting = sorted({c["source_class"] for c in checks if c.get("result") == "refuted"})
    corrob = sorted({c["source_class"] for c in checks if c.get("result") == "corroborated"})
    if len(refuting) >= MIN_DEBUNK_CLASSES:
        adj, verdict = 0.0, "DEBUNKED"
    elif refuting:
        adj, verdict = round(original * WEAKEN_MULT, 4), "WEAKENED"
    elif claim_type == "F" and len(corrob) >= MIN_DEBUNK_CLASSES:
        adj, verdict = round(min(original * CONFIRM_MULT, CONFIRM_CAP), 4), "CONFIRMED"
    elif claim_type == "P":
        # A predictive target (a plan, a forecast, a policy). Nothing about the FUTURE was measured,
        # so NO confidence adjustment is justified: the 0.50 cap below is the intel "could not verify"
        # penalty and applying it here would be fake punishment, while CONFIRMED is forbidden for
        # type P. The product of red-teaming a type-P target is the kill-condition + review date;
        # its PREMISES are separate type-F claims and a refuted premise still weakens the plan
        # (that path is handled by the two branches above, not here).
        adj, verdict = original, "FALSIFICATION_DEFINED"
    else:
        # Type F with 0 refutations: a fact we could not re-derive does not get stronger.
        adj, verdict = round(min(original, UNTESTED_CAP), 4), "UNTESTED"
    return {"verdict": verdict, "adjusted_confidence": adj,
            "refuting_source_classes": refuting, "corroborating_source_classes": corrob,
            "checks_executed": len(checks),
            "summary": (f"{len(checks)} check(s) executed; {len(refuting)} independent refuting "
                        f"source class(es) {refuting or '-'}; {len(corrob)} corroborating "
                        f"{corrob or '-'}; falsification="
                        f"{'defined' if falsification else 'NOT DEFINED'}; "
                        f"review_date={review_date or 'none'}")}


def cmd_redteam(a):
    """Record a red-team attack: checks must have EXECUTED; the verdict is computed, not asserted."""
    src = Path(a.checks)
    if not src.exists():
        die(f"checks file not found: {src}")
    try:
        checks = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        die(f"checks file is not valid JSON: {e}")
    if not isinstance(checks, list) or not checks:
        die("checks must be a non-empty JSON list -- a report with no attack attempted is not a report")
    if a.claim_type not in CLAIM_TYPES:
        die(f"--claim-type must be one of {sorted(CLAIM_TYPES)}")
    for i, c in enumerate(checks, 1):
        missing = [k for k in ("source_class", "kind", "executed", "command", "output_hash", "result")
                   if k not in c]
        if missing:
            die(f"check {i} missing field(s): {missing}")
        if c["result"] not in CHECK_RESULTS:
            die(f"check {i} result must be one of {sorted(CHECK_RESULTS)}")
        if c["executed"] is not True:
            die(f"check {i} did not execute -- a prose attack is a VOID report (INT-05 interlock)")
    if a.claim_type == "P" and not (a.falsification and a.review_date):
        die("a type-P (predictive/policy) claim needs --falsification AND --review-date before it "
            "may be red-teamed: for these, the falsification condition IS the product")
    try:
        original = float(a.original)
    except (TypeError, ValueError):
        die("--original must be a number")
    rt = rt_engine(a.claim_type, original, checks, a.falsification, a.review_date)
    append("redteam_attack", {"claim_id": a.claim_id, "claim_type": a.claim_type, "subject": a.subject,
                              "statement": a.statement, "by": a.by, "original_confidence": original,
                              **rt, "check_hashes": [c["output_hash"] for c in checks],
                              "falsification": a.falsification, "review_date": a.review_date})
    print(f"[S:OK|gs|redteam] {a.claim_id} ({rt['verdict']}) confidence "
          f"{original} -> {rt['adjusted_confidence']}")
    print("  " + rt["summary"])
    return 0


# ------------------------------------------------------------------ learning governance
# A market result is not a lesson. Ladder: L0 observation -> L1 pattern -> L2 cohort -> L3
# out-of-sample -> L4 shadow/paper -> L5 policy. Nothing is promoted by a single outcome, a forecast
# error is never a policy error, and UNKNOWN is a legal, frequent result ("NO LEARNING").
# THRESHOLDS ARE PROVISIONAL: N_PROVISIONAL comes from the fleet's existing n>=3 convention, NOT from
# measurement -- the design says so explicitly, and it must never be presented as a measured bar.
TASK_CLASSES = {"DETERMINISTIC", "STOCHASTIC", "NON_STATIONARY", "UNKNOWN"}
CLASSIFICATIONS = {"EXECUTION_DEVIATION", "FORECAST_ERROR", "POLICY_EVIDENCE", "VARIANCE", "UNKNOWN"}
LEVELS = ["L0", "L1", "L2", "L3", "L4", "L5"]
N_PROVISIONAL = 3
FREEZE_FIELDS = ("thesis", "evidence_refs", "expected", "uncertainty", "confidence", "horizon",
                 "benchmark", "considered")


def _num(text):
    """First number in a string ('alpha=+5%' -> 5.0). None when unparseable -- never guessed."""
    if text is None:
        return None
    m = re.search(r"[-+]?\d+(?:\.\d+)?", str(text))
    return float(m.group(0)) if m else None


def cmd_freeze(a):
    """Pre-decision freeze: the immutable record a later result is judged against."""
    if a.task_class not in TASK_CLASSES:
        die(f"--task-class must be one of {sorted(TASK_CLASSES)}")
    missing = [f for f in FREEZE_FIELDS if not getattr(a, f, None)]
    if missing:
        die(f"freeze refused -- missing {missing}. A decision frozen without these cannot be judged "
            f"later, and a forecast that is not frozen beforehand is hindsight, not prediction.")
    try:
        conf = float(a.confidence)
    except (TypeError, ValueError):
        die("--confidence must be a number between 0 and 1")
    if not 0.0 <= conf <= 1.0:
        die("--confidence must be between 0 and 1")
    expected = _num(a.expected)
    if expected is None:
        die("--expected must contain a number (e.g. 'alpha=+5%'): an unmeasurable expectation "
            "cannot be scored later, so it is refused at the only moment it can still be fixed")
    append("decision", {"id": a.id, "mission": a.mission, "task_class": a.task_class, "policy": a.policy,
                        "regime": a.regime, "thesis": a.thesis, "evidence_refs": a.evidence_refs,
                        "expected": a.expected, "expected_num": expected,
                        "uncertainty": a.uncertainty, "confidence": conf, "horizon": a.horizon,
                        "benchmark": a.benchmark, "chosen": a.chosen, "considered": a.considered,
                        "horizon_end": getattr(a, "horizon_end", None),
                        # cohort keys (all optional): without them a cohort cannot be sliced by
                        # policy version / candidate class / evidence class, and mixing them would
                        # silently merge incomparable observations.
                        "policy_version": getattr(a, "policy_version", None),
                        "candidate_class": getattr(a, "candidate_class", None),
                        "evidence_class": getattr(a, "evidence_class", None)})
    print(f"[S:OK|gs|freeze] {a.id} frozen: expected={a.expected!r} ({expected}) conf={conf} "
          f"horizon={a.horizon} benchmark={a.benchmark}")
    return 0


def cmd_outcome(a):
    """Record what actually happened. UNKNOWN is legal; an invented cause for it is not."""
    if a.classification not in CLASSIFICATIONS:
        die(f"--classification must be one of {sorted(CLASSIFICATIONS)}")
    events, _ = read_events()
    dec = {e["payload"]["id"]: e["payload"] for e in events if e["kind"] == "decision"}
    d = dec.get(a.decision)
    if not d:
        die(f"no frozen decision {a.decision!r} -- an outcome must be linked to a forecast that "
            f"existed BEFORE it (otherwise it is hindsight)")
    if not a.source or not a.source_id:
        die("an outcome must name --source and --source-id: it is recomputed from RAW, never asserted")
    if not a.basis:
        die("--basis is required -- say how the outcome was derived from RAW")
    if a.classification == "UNKNOWN" and a.cause:
        die("classification=UNKNOWN must NOT carry a cause: forcing an explanation out of "
            "insufficient evidence is the exact failure mode this gate exists to block")
    actual = _num(a.actual)
    if actual is None:
        die("--actual must contain a number (e.g. 'alpha=+1%')")
    err = round(actual - d["expected_num"], 4) if d.get("expected_num") is not None else None
    # Structured shadow cohort: the REJECTED basket measured over the same window. It needs no
    # forecast (measure, do not predict) and it is what makes false-rejection computable later.
    rej_alpha = _num(getattr(a, "rejected_alpha", None))
    try:
        rej_n = int(a.rejected_n) if getattr(a, "rejected_n", None) not in (None, "") else None
    except (TypeError, ValueError):
        rej_n = None
    append("outcome", {"decision": a.decision, "policy": d.get("policy"), "task_class": d.get("task_class"),
                       "regime": d.get("regime"), "actual": a.actual, "actual_num": actual,
                       "forecast_error": err, "classification": a.classification, "basis": a.basis,
                       "source": a.source, "source_id": a.source_id, "cause": a.cause,
                       "policy_version": d.get("policy_version"),
                       "candidate_class": d.get("candidate_class"),
                       "evidence_class": d.get("evidence_class"),
                       "rejected_alpha": rej_alpha, "rejected_n": rej_n})
    print(f"[S:OK|gs|outcome] {a.decision}: {a.classification} actual={a.actual!r} "
          f"forecast_error={err} (this is an OBSERVATION, not a lesson)")
    return 0


def learning_view():
    """Derived (nothing stored): per policy -- cohort size, classification mix, forecast bias, regimes."""
    events, _ = read_events()
    dec = {}
    for e in events:
        if e["kind"] == "decision":
            dec[e["payload"]["id"]] = e["payload"]
        elif e["kind"] == "policy":
            dec.setdefault("__policy__", {})
    pol = {}
    for e in events:
        if e["kind"] == "policy":
            pol[e["payload"]["id"]] = {"level": "L0", "review_date": e["payload"].get("review_date"),
                                       "task_class": e["payload"].get("task_class")}
        elif e["kind"] == "promotion":
            pid = e["payload"].get("policy")
            pol.setdefault(pid, {})
            pol[pid]["level"] = e["payload"].get("to", "L0")
            pol[pid]["review_date"] = e["payload"].get("review_date") or pol[pid].get("review_date")
    stats = {}
    for e in events:
        if e["kind"] != "outcome":
            continue
        p = e["payload"]
        d = dec.get(p.get("decision")) or {}
        pid = p.get("policy") or d.get("policy") or "(no policy)"
        s = stats.setdefault(pid, {"n": 0, "classes": {}, "regimes": set(), "errs": [], "wins": 0,
                                   "losses": 0, "oos": False, "shadow": False, "task_class": None,
                                   "cohorts": set(), "rej_alphas": [], "rej_n": 0})
        s["n"] += 1
        s["classes"][p["classification"]] = s["classes"].get(p["classification"], 0) + 1
        s["regimes"].add(p.get("regime") or d.get("regime") or "unknown")
        s["task_class"] = p.get("task_class") or d.get("task_class")
        # Cohort keys. A missing key reads "n/a" -- never a guess, and never merged with a real key.
        s["cohorts"].add((p.get("policy_version") or d.get("policy_version") or "n/a",
                          p.get("candidate_class") or d.get("candidate_class") or "n/a",
                          p.get("evidence_class") or d.get("evidence_class") or "n/a"))
        if p.get("rejected_alpha") is not None:
            s["rej_alphas"].append(float(p["rejected_alpha"]))
            s["rej_n"] += int(p.get("rejected_n") or 0)
        if p.get("forecast_error") is not None:
            s["errs"].append(p["forecast_error"])
            if p["forecast_error"] > 0:
                s["wins"] += 1
            elif p["forecast_error"] < 0:
                s["losses"] += 1
        if p.get("classification") == "POLICY_EVIDENCE":
            s["oos"] = s["oos"] or bool(p.get("out_of_sample"))
    return pol, stats, dec


def promo_blockers(task_class, s, level, oos, shadow):
    """Why a promotion is refused. Every block is a rule, not a judgement."""
    b = []
    n = s.get("n", 0)
    if task_class != "DETERMINISTIC" and n < N_PROVISIONAL:
        b.append(f"cohort n={n} < {N_PROVISIONAL} (PROVISIONAL threshold, not a measured one)")
    unknown = (s.get("classes") or {}).get("UNKNOWN", 0)
    if n and unknown * 2 > n:
        b.append(f"{unknown}/{n} outcomes are UNKNOWN -- there is nothing to promote")
    if task_class in ("STOCHASTIC", "NON_STATIONARY"):
        if (s.get("wins", 0) == 0) or (s.get("losses", 0) == 0):
            b.append("cohort has only wins or only losses -- cannot separate skill from a regime")
        if not s.get("errs"):
            b.append("no measurable forecast error yet -- calibration is impossible")
    if task_class == "NON_STATIONARY" and len(s.get("regimes") or []) < 2:
        b.append(f"non-stationary task observed in only {len(s.get('regimes') or [])} regime(s)")
    if LEVELS.index(level) >= LEVELS.index("L3") and not oos:
        b.append("out-of-sample / holdout evidence required from L3")
    if LEVELS.index(level) >= LEVELS.index("L4") and not shadow:
        b.append("shadow / paper record required from L4")
    if level == "L5" and not (s.get("n", 0) >= N_PROVISIONAL):
        b.append("commander-level doctrine change needs a cohort too")
    return b


def cmd_ladder(a):
    """Print what the evidence actually supports, per policy. Derived -- nothing is written."""
    pol, stats, _dec = learning_view()
    if not stats:
        print("ladder: no outcomes recorded yet -- everything is at L0 OBSERVATION. NO LEARNING is a "
              "legal result and today it is the correct one.")
        return 0
    for pid in sorted(stats):
        s = stats[pid]
        lv = (pol.get(pid) or {}).get("level", "L0")
        errs = s["errs"]
        bias = round(sum(errs) / len(errs), 3) if errs else None
        unknown = s["classes"].get("UNKNOWN", 0)
        print(f"{pid}: level={lv} n={s['n']} regimes={len(s['regimes'])} "
              f"wins={s['wins']} losses={s['losses']} forecast_bias={bias} "
              f"({len(errs)}/{s['n']} measurable) unknown={unknown}/{s['n']}")
        print(f"   classes={s['classes']}")
        coh = sorted(s.get("cohorts") or [])
        print("   cohort slice (policy_version, candidate_class, evidence_class): "
              + ("; ".join(f"({v},{c},{e})" for v, c, e in coh) if coh else
                 "n/a -- no cohort keys on these events (never guessed)"))
        rej = s.get("rej_alphas") or []
        if rej:
            ralpha = round(sum(rej) / len(rej), 3)
            signal = (ralpha > (bias or 0))
            print(f"   shadow cohort (rejected names, MEASURED not predicted): n={s.get('rej_n')} "
                  f"rejected_alpha={ralpha:+.2f}% vs accepted_alpha="
                  f"{bias if bias is not None else 'n/a'} -- "
                  + ("false-rejection SIGNAL: investigate a cohort, never auto-promote"
                     if signal else "no false-rejection signal yet"))
        else:
            print("   shadow cohort: no rejected-basket measurement recorded yet (n/a, not assumed)")
        nxt = LEVELS[min(LEVELS.index(lv) + 1, len(LEVELS) - 1)]
        blk = promo_blockers(s.get("task_class") or "UNKNOWN", s, nxt, s["oos"], s["shadow"])
        if blk:
            print(f"   to {nxt}: BLOCKED -- " + "; ".join(blk))
        else:
            print(f"   to {nxt}: evidence bar met (promotion still needs the objection round + approval)")
    return 0


def cmd_promote(a):
    """The learning gate: promote a policy one level, or refuse and say why."""
    pol, stats, _dec = learning_view()
    level = (pol.get(a.policy) or {}).get("level", "L0")
    if a.policy not in stats and a.policy not in pol:
        die(f"unknown policy {a.policy!r}: no outcomes and no policy record")
    s = stats.get(a.policy, {"n": 0, "classes": {}, "regimes": set(), "errs": [], "wins": 0, "losses": 0,
                             "oos": False, "shadow": False, "task_class": None})
    if LEVELS.index(level) >= len(LEVELS) - 1:
        die(f"{a.policy} is already at L5; further change is a doctrine change, not a promotion")
    nxt = LEVELS[LEVELS.index(level) + 1]
    if a.changed is None or not str(a.changed).strip():
        die("a promotion must name a measurable --changed attribute (anti-theatre, same rule as ACCEPT)")
    blk = promo_blockers(a.task_class or s.get("task_class") or "UNKNOWN", s, nxt,
                         a.oos is True or s["oos"], a.shadow is True or s["shadow"])
    if blk:
        die(f"promotion of {a.policy} to {nxt} REFUSED -- " + "; ".join(blk))
    append("promotion", {"policy": a.policy, "from": level, "to": nxt, "task_class": a.task_class,
                         "changed": a.changed, "evidence": a.evidence, "review_date": a.review_date,
                         "n": s["n"], "cohort": s["classes"]})
    print(f"[S:OK|gs|promote] {a.policy} {level} -> {nxt} (n={s['n']}, changed={a.changed})")
    return 0


def cmd_demote(a):
    """Downgrades are always allowed and cheap -- a ladder that only goes up is not a ladder."""
    pol, _stats, _dec = learning_view()
    level = (pol.get(a.policy) or {}).get("level", "L0")
    nxt = a.to or LEVELS[max(0, LEVELS.index(level) - 1)]
    if LEVELS.index(nxt) >= LEVELS.index(level):
        die(f"--to {nxt} is not a downgrade from {level}")
    if not a.reason:
        die("a downgrade needs --reason (the review date is what makes it reversible)")
    append("demotion", {"policy": a.policy, "from": level, "to": nxt, "reason": a.reason,
                        "review_date": a.review_date})
    print(f"[S:OK|gs|demote] {a.policy} {level} -> {nxt} ({a.reason})")
    return 0


def cmd_policy(a):
    """Register a policy as a hypothesis with a validity window -- never a permanent truth."""
    if a.task_class not in TASK_CLASSES:
        die(f"--task-class must be one of {sorted(TASK_CLASSES)}")
    append("policy", {"id": a.id, "task_class": a.task_class, "universe": a.universe, "regime": a.regime,
                      "assumptions": a.assumptions, "window": a.window,
                      "last_validated": a.last_validated, "review_date": a.review_date,
                      "invalidation": a.invalidation})
    print(f"[S:OK|gs|policy] {a.id} registered at L0 (review by {a.review_date})")
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="gs.py", description="General Staff institutional store")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init").set_defaults(fn=cmd_init)

    p = sub.add_parser("policy")
    for f in ("id", "task_class", "universe", "regime", "assumptions", "window", "last_validated",
              "review_date", "invalidation"):
        p.add_argument("--" + f.replace("_", "-"), dest=f,
                       required=f in ("id", "task_class", "review_date"))
    p.set_defaults(fn=cmd_policy)

    p = sub.add_parser("freeze")
    for f in ("id", "mission", "task_class", "policy", "regime", "thesis", "evidence_refs", "expected",
              "uncertainty", "confidence", "horizon", "horizon_end", "benchmark", "chosen", "considered",
              "policy_version", "candidate_class", "evidence_class"):
        p.add_argument("--" + f.replace("_", "-"), dest=f, required=f in ("id", "task_class"))
    p.set_defaults(fn=cmd_freeze)

    p = sub.add_parser("outcome")
    for f in ("decision", "actual", "source", "source_id", "classification", "basis", "cause",
              "rejected_alpha", "rejected_n"):
        p.add_argument("--" + f.replace("_", "-"), dest=f,
                       required=f in ("decision", "actual", "source", "classification", "basis"))
    p.set_defaults(fn=cmd_outcome)

    sub.add_parser("ladder").set_defaults(fn=cmd_ladder)

    p = sub.add_parser("promote")
    for f in ("policy", "task_class", "changed", "evidence", "review_date"):
        p.add_argument("--" + f.replace("_", "-"), dest=f,
                       required=f in ("policy", "changed", "review_date"))
    p.add_argument("--oos", action="store_true")
    p.add_argument("--shadow", action="store_true")
    p.set_defaults(fn=cmd_promote)

    p = sub.add_parser("demote")
    for f in ("policy", "to", "reason", "review_date"):
        p.add_argument("--" + f.replace("_", "-"), dest=f, required=f in ("policy", "reason", "review_date"))
    p.set_defaults(fn=cmd_demote)

    p = sub.add_parser("redteam")
    for f in ("claim_id", "claim_type", "subject", "statement", "original", "checks", "falsification",
              "review_date", "by"):
        p.add_argument("--" + f.replace("_", "-"), dest=f,
                       required=f in ("claim_id", "claim_type", "original", "checks"))
    p.set_defaults(fn=cmd_redteam)

    p = sub.add_parser("new")
    for f in ("id", "intent", "objective", "end_state", "tier", "authority", "success", "evidence",
              "schwerpunkt", "parent", "constraints"):
        p.add_argument("--" + f.replace("_", "-"), dest=f)
    p.set_defaults(fn=cmd_new)

    p = sub.add_parser("order")
    p.add_argument("--id", required=True)
    for f in ("purpose", "end_state", "authority", "constraints", "reporting", "escalation", "verification", "executor"):
        p.add_argument("--" + f.replace("_", "-"), dest=f)
    p.set_defaults(fn=cmd_order)

    p = sub.add_parser("state")
    p.add_argument("--id", required=True)
    p.add_argument("--to", required=True)
    for f in ("reason", "executor", "evidence", "on", "eta", "blocker", "next", "owner", "cause", "approval"):
        p.add_argument("--" + f)
    p.set_defaults(fn=cmd_state)

    p = sub.add_parser("objection")
    for f in ("mission", "oid", "by", "type", "text", "evidence"):
        p.add_argument("--" + f, required=f in ("mission", "oid", "by", "type", "text"))
    p.set_defaults(fn=cmd_objection)

    p = sub.add_parser("respond")
    for f in ("mission", "oid", "by", "response", "reason_type", "changed", "note", "owner", "due"):
        p.add_argument("--" + f.replace("_", "-"), dest=f, required=f in ("mission", "oid", "response"))
    p.set_defaults(fn=cmd_respond)

    p = sub.add_parser("verify")
    for f in ("mission", "by", "result", "raw_inputs", "recomputed", "context_exposed", "note"):
        p.add_argument("--" + f.replace("_", "-"), dest=f, required=f in ("mission", "result"))
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("aar")
    p.add_argument("--mission", required=True)
    for f in ("expected", "observed", "delta", "cause", "failed_assumption", "evidence", "lesson",
              "capability", "doctrine"):
        p.add_argument("--" + f.replace("_", "-"), dest=f)
    p.set_defaults(fn=cmd_aar)

    p = sub.add_parser("fingerprint")
    p.add_argument("--fp", required=True)
    p.add_argument("--subsystem")
    p.add_argument("--root-cause-type")
    p.add_argument("--evidence")
    p.set_defaults(fn=cmd_fingerprint)

    p = sub.add_parser("cap")
    for f in ("id", "task_class", "result", "spec_defect", "note"):
        p.add_argument("--" + f.replace("_", "-"), dest=f, required=f in ("id", "task_class", "result"))
    p.set_defaults(fn=cmd_cap)

    p = sub.add_parser("gap")
    for f in ("id", "missing", "evidence", "frequency", "workaround_cost", "owner", "due", "decision"):
        p.add_argument("--" + f.replace("_", "-"), dest=f, required=f in ("id", "missing"))
    p.set_defaults(fn=cmd_gap)

    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    p = sub.add_parser("log")
    p.add_argument("--mission")
    p.set_defaults(fn=cmd_log)
    return ap


def _normalise_argv(argv):
    """Let values that START with '-' be written the natural way.

    argparse reads a token like `-2..+12` as an option, so `--uncertainty -2..+12` dies with
    "expected one argument" -- and a forecast RANGE naturally starts with a minus (measured
    2026-09-19 on the freeze command). Rewrite that one case to the `--flag=value` form so the
    natural spelling works instead of forcing every caller to know the workaround.
    """
    out, i = [], 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--uncertainty" and i + 1 < len(argv) and argv[i + 1].startswith("-"):
            out.append("--uncertainty=" + argv[i + 1])
            i += 2
            continue
        out.append(tok)
        i += 1
    return out


def main():
    args = build_parser().parse_args(_normalise_argv(sys.argv[1:]))
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
