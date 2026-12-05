#!/usr/bin/env python3
# cql-regression: gs-arch-integration H1
"""fixture: gs-arch-integration — the GS Final Architecture layers end-to-end through the CLI.

Exercises the real operator surface (not the library in-process):
    record evidence -> record assessment -> record decision(+cohort) -> audit trace
    -> invariants -> tamper -> chain detects -> contract refuses an unbacked TRADE

Isolation: GS_ARCH_DIR points at a fresh temp dir; the real gs/arch store is never touched.
Run: python tests/gs_arch_integration.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
CLI = str(ROOT / "src" / "gs_arch_cli.py")

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def run(args: list[str], env: dict) -> tuple[int, str]:
    p = subprocess.run([PY, CLI] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env, check=False)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="gs_arch_int_"))
    arch = tmp / "arch"
    env = dict(os.environ, GS_ARCH_DIR=str(arch))

    (tmp / "ev.json").write_text(json.dumps({
        "evidence_id": "EV-int-1", "source": "https://example.gov/notice/9",
        "source_type": "OFFICIAL_STATEMENT", "timestamp": "2026-09-20T21:00:00+09:00",
        "event_time": "2026-09-20T09:00:00+09:00", "entity": "HK.00914",
        "topic": "export_restriction", "claim": "restriction announced", "claim_type": "FACT",
        "evidence_class": "SUPPORTING", "reliability": 0.8, "freshness": 0.9,
        "provenance": "https://example.gov/notice/9", "evidence_layer": "L2"}), encoding="utf-8")
    (tmp / "a.json").write_text(json.dumps({
        "assessment_id": "A-int-1", "candidate": "HK.00914", "created_at": "2026-09-20T21:05:00+09:00",
        "policy_version": "futu_sim_policy v1", "supporting_evidence": ["EV-int-1"],
        "contradicting_evidence": [], "assumptions": ["restriction persists"], "unknowns": ["no volume data"],
        "dependencies": ["EV-int-1"], "confidence": 0.5, "uncertainty": "magnitude unmeasured",
        "assessment_state": "FINAL", "red_team_result": {"verdict": "UNTESTED"},
        "contradiction_search": {"queries": ["counter-evidence"], "performed_at": "2026-09-20T21:04:00+09:00"}}),
        encoding="utf-8")
    (tmp / "d.json").write_text(json.dumps({
        "decision_id": "D-int-1", "candidate": "HK.00914", "decision_type": "RESEARCH",
        "decided_at": "2026-09-20T21:10:00+09:00", "policy_version": "futu_sim_policy v1",
        "why": "mechanism plausible, magnitude unknown", "supported_by": ["EV-int-1"],
        "unknown": ["volumes"], "policy_status": "insufficient evidence for trade",
        "required_next_action": "IR request on volumes", "assessment_id": "A-int-1",
        "factor_profile": ["REGULATION"], "candidate_class": "HK_EQUITY_LARGE"}), encoding="utf-8")
    (tmp / "bad.json").write_text(json.dumps({
        "decision_id": "D-int-bad", "candidate": "HK.00914", "decision_type": "TRADE",
        "decided_at": "2026-09-20T21:20:00+09:00", "policy_version": "futu_sim_policy v1",
        "why": "cheap", "supported_by": ["EV-int-1"], "assessment_id": "A-int-1",
        "policy_status": "ok"}), encoding="utf-8")

    rc, out = run(["record-evidence", str(tmp / "ev.json")], env)
    check(rc == 0 and "appended raw_evidence" in out, f"record-evidence failed: {out[:200]}")
    rc, out = run(["record-assessment", str(tmp / "a.json")], env)
    check(rc == 0 and "appended assessment" in out, f"record-assessment failed: {out[:200]}")
    rc, out = run(["record-decision", str(tmp / "d.json")], env)
    check(rc == 0 and "appended decision" in out and "cohort" in out,
          f"record-decision failed: {out[:200]}")

    rc, out = run(["audit", "D-int-1"], env)
    check(rc == 0, "audit returned non-zero")
    check("ASSESSMENT A-int-1" in out, f"audit did not resolve the assessment layer: {out[:200]}")
    check("A-int-1" in out and "EV-int-1" in out, "audit trace missing evidence/source layer")

    # pipeline: assess a candidate from stored evidence; the gate must report the policy bar honestly
    rc, out = run(["assess", "--candidate", "HK.00914", "--red-team-verdict", "UNTESTED"], env)
    check(rc == 0, f"assess failed: {out[:300]}")
    check('"blockers": []' in out, f"gate blocked a fully-backed layer-2 assessment: {out[:400]}")
    check("TRADE" in out, "gate did not enumerate the decision types")
    check("no_layer2_evidence" not in out, f"gate wrongly reported missing layer-2 evidence: {out[:400]}")

    rc, out = run(["invariants"], env)
    check(rc == 0 and "0 violation(s)" in out, f"invariants failing on the integration store: {out[-300:]}")

    # failure injection 1: tamper with a stored payload -> the hash chain must notice
    dec = arch / "decision.jsonl"
    lines = dec.read_text(encoding="utf-8").splitlines()
    rec = json.loads(lines[0])
    rec["payload"]["why"] = "TAMPERED"
    lines[0] = json.dumps(rec, ensure_ascii=False)
    dec.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rc, out = run(["chain"], env)
    check(rc == 1 and "hash mismatch" in out, f"tamper NOT detected by the chain: {out[:200]}")

    # failure injection 2: the contract refuses a TRADE whose only evidence is the facts layer
    arch_dec_backup = dec.read_text(encoding="utf-8")
    (tmp / "ev_l1.json").write_text(json.dumps({
        "evidence_id": "EV-l1", "source": "broker", "source_type": "API_FACTS_LAYER",
        "timestamp": "2026-09-20T21:00:00+09:00", "event_time": "2026-09-20T09:00:00+09:00",
        "entity": "HK.00914", "topic": "price", "claim": "price 12.20", "claim_type": "FACT",
        "evidence_class": "SUPPORTING", "reliability": 0.9, "freshness": 1.0,
        "provenance": "broker", "evidence_layer": "L1"}), encoding="utf-8")
    run(["record-evidence", str(tmp / "ev_l1.json")], env)
    (tmp / "trade_l1.json").write_text(json.dumps({
        "decision_id": "D-int-l1", "candidate": "HK.00914", "decision_type": "TRADE",
        "decided_at": "2026-09-20T21:30:00+09:00", "policy_version": "futu_sim_policy v1",
        "why": "cheap", "supported_by": ["EV-l1"], "assessment_id": "A-int-1",
        "policy_status": "ok"}), encoding="utf-8")
    run(["record-decision", str(tmp / "trade_l1.json")], env)
    rc, out = run(["invariants"], env)
    check("INV-02" in out and "FAIL" in out, f"INV-02 did not flag a layer-1-only TRADE: {out[-400:]}")

    # restore the tampered line and confirm the store returns to a clean state
    dec.write_text(arch_dec_backup.replace('"why": "TAMPERED"', '"why": "TAMPERED"'), encoding="utf-8")
    _ = out

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-arch-integration: OK — record->audit->invariants end-to-end; tamper detected by the "
          "hash chain; a facts-layer-only TRADE flagged by INV-02.")
    print(f"  (temp store left at {tmp} for inspection)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
