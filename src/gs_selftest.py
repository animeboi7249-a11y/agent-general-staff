#!/usr/bin/env python
"""gs_selftest.py -- acceptance check for scripts/gs.py.

Every enforcement rule gets BOTH directions:
    a refusal case (the guard must fire) and an acceptance case (the legal path must pass).
Exit 0 = all expectations met; non-zero = the enforcement has no teeth.

Run:  python scripts/gs_selftest.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE.parent
PY = sys.executable
GS_PY = HERE / "gs.py"

results: list[tuple[str, bool, str]] = []


def run(env, *args, expect_ok: bool, label: str):
    p = subprocess.run([PY, str(GS_PY), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env, timeout=120, check=False)
    ok = (p.returncode == 0) if expect_ok else (p.returncode != 0)
    detail = (p.stdout or "").strip().splitlines()
    err = (p.stderr or "").strip().splitlines()
    msg = (detail[-1] if detail else "") or (err[-1] if err else "")
    results.append((label, ok, msg[:120]))
    return p


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="gs_selftest_"))
    env = dict(os.environ, GS_DIR=str(tmp))
    try:
        run(env, "init", expect_ok=True, label="init creates a fresh store")

        # --- R2/R9: mission record mandatory fields -------------------------------
        run(env, "new", "--id", "M-S1", "--intent", "test", expect_ok=False,
            label="REFUSE: mission without mandatory fields")
        run(env, "new", "--id", "M-S1", "--intent", "canary", "--objective", "prove the gate",
            "--end-state", "gate proven", "--tier", "T2", "--authority", "R1",
            "--success", "all expectations met", "--evidence", "selftest stdout",
            "--schwerpunkt", "state machine", expect_ok=True, label="ACCEPT: full mission record")

        # --- R2: guards -----------------------------------------------------------
        run(env, "state", "--id", "M-S1", "--to", "ACTIVE", expect_ok=False,
            label="REFUSE: ACTIVE without Mission Order")
        run(env, "order", "--id", "M-S1", "--purpose", "prove it", "--end-state", "proven",
            "--authority", "R1", "--constraints", "sandbox only", "--reporting", "on close",
            "--escalation", "never", "--verification", "recompute from RAW", "--executor", "me",
            expect_ok=True, label="ACCEPT: mission order")
        run(env, "state", "--id", "M-S1", "--to", "ACTIVE", expect_ok=True, label="ACCEPT: ACTIVE with order")
        run(env, "state", "--id", "M-S1", "--to", "VERIFYING", expect_ok=False,
            label="REFUSE: VERIFYING without evidence artifact")
        run(env, "state", "--id", "M-S1", "--to", "WAITING", expect_ok=False,
            label="REFUSE: WAITING without --on/--eta")
        run(env, "state", "--id", "M-S1", "--to", "BLOCKED", expect_ok=False,
            label="REFUSE: BLOCKED without blocker/next/owner")
        run(env, "state", "--id", "M-S1", "--to", "FAILED", expect_ok=False,
            label="REFUSE: FAILED without cause")

        # --- R3: verifier must recompute from RAW ---------------------------------
        run(env, "verify", "--mission", "M-S1", "--result", "PASS", "--raw-inputs", "a.pdf",
            expect_ok=False, label="REFUSE: PASS verify without recomputed values")
        run(env, "verify", "--mission", "M-S1", "--result", "PASS", "--raw-inputs", "a.pdf,b.json",
            "--recomputed", "pages=3", expect_ok=True, label="ACCEPT: PASS verify with recomputation")

        # --- R4: open objection blocks completion ---------------------------------
        run(env, "objection", "--mission", "M-S1", "--oid", "O-1", "--by", "GS-4",
            "--type", "MISSING_EVIDENCE", "--text", "no raw evidence for the claim",
            "--evidence", "a.pdf", expect_ok=True, label="ACCEPT: typed objection")
        run(env, "state", "--id", "M-S1", "--to", "COMPLETED", expect_ok=False,
            label="REFUSE: COMPLETED with unanswered objection")

        # --- R5: ACCEPT needs a measurable attribute change -----------------------
        run(env, "respond", "--mission", "M-S1", "--oid", "O-1", "--by", "GS-2",
            "--response", "ACCEPT", expect_ok=False,
            label="REFUSE: ACCEPT without --changed (anti-theatre)")
        run(env, "respond", "--mission", "M-S1", "--oid", "O-1", "--by", "GS-2",
            "--response", "REJECT_WITH_REASON", "--reason-type", "MAJORITY", expect_ok=False,
            label="REFUSE: REJECT on majority (only EVIDENCE|AUTHORITY allowed)")
        run(env, "respond", "--mission", "M-S1", "--oid", "O-1", "--by", "GS-2",
            "--response", "ACCEPT", "--changed", "pages", "--note", "baseline replaced",
            expect_ok=True, label="ACCEPT: ACCEPT with measurable change")

        # --- R3 again: now completion is allowed ----------------------------------
        run(env, "state", "--id", "M-S1", "--to", "COMPLETED", expect_ok=True,
            label="ACCEPT: COMPLETED after verify PASS + objections answered")
        run(env, "check", expect_ok=True,
            label="check: clean store (accepted change visible in verify.recomputed)")

        # --- R7: reversed objection must be detected ------------------------------
        run(env, "new", "--id", "M-S2", "--intent", "revert probe", "--objective", "probe",
            "--end-state", "probe", "--tier", "T2", "--authority", "R1", "--success", "probe",
            "--evidence", "selftest", "--schwerpunkt", "probe", expect_ok=True, label="ACCEPT: mission 2")
        run(env, "order", "--id", "M-S2", "--purpose", "p", "--end-state", "e", "--authority", "R1",
            "--verification", "recompute", "--executor", "me", expect_ok=True, label="ACCEPT: order 2")
        run(env, "state", "--id", "M-S2", "--to", "ACTIVE", expect_ok=True, label="ACCEPT: active 2")
        run(env, "verify", "--mission", "M-S2", "--result", "PASS", "--raw-inputs", "x.txt",
            "--recomputed", "size=10", expect_ok=True, label="ACCEPT: verify 2")
        run(env, "objection", "--mission", "M-S2", "--oid", "O-2", "--by", "GS-4", "--type", "RISK",
            "--text", "risk understated", "--evidence", "x.txt", expect_ok=True, label="ACCEPT: objection 2")
        run(env, "respond", "--mission", "M-S2", "--oid", "O-2", "--by", "GS-2", "--response", "ACCEPT",
            "--changed", "risk", expect_ok=True, label="ACCEPT: accept with change (risk)")
        run(env, "state", "--id", "M-S2", "--to", "COMPLETED", expect_ok=True, label="ACCEPT: complete 2")
        p = run(env, "check", expect_ok=False,
                label="DETECT: OBJECTION_REVERTED (accepted 'risk' absent from later evidence)")
        if "OBJECTION_REVERTED" not in (p.stdout + p.stderr):
            results.append(("DETECT: reason string present", False, "OBJECTION_REVERTED not reported"))

        # --- R6: all-reject with evidence-backed objection -> suspected ------------
        run(env, "new", "--id", "M-S3", "--intent", "theatre probe", "--objective", "q",
            "--end-state", "q", "--tier", "T2", "--authority", "R1", "--success", "q",
            "--evidence", "selftest", "--schwerpunkt", "q", expect_ok=True, label="ACCEPT: mission 3")
        run(env, "order", "--id", "M-S3", "--purpose", "p", "--end-state", "e", "--authority", "R1",
            "--verification", "recompute", "--executor", "me", expect_ok=True, label="ACCEPT: order 3")
        run(env, "state", "--id", "M-S3", "--to", "ACTIVE", expect_ok=True, label="ACCEPT: active 3")
        for n in (1, 2):
            run(env, "objection", "--mission", "M-S3", "--oid", f"O-3{n}", "--by", "GS-4",
                "--type", "MISSING_EVIDENCE", "--text", f"objection {n}", "--evidence", "e1",
                expect_ok=True, label=f"ACCEPT: objection 3.{n}")
            run(env, "respond", "--mission", "M-S3", "--oid", f"O-3{n}", "--by", "GS-2",
                "--response", "REJECT_WITH_REASON", "--reason-type", "EVIDENCE",
                expect_ok=True, label=f"ACCEPT: reject 3.{n} on evidence")
        p = run(env, "check", expect_ok=False,
                label="DETECT: DEBATE_THEATRE_SUSPECTED (all reject + evidence-backed objections)")
        if "DEBATE_THEATRE_SUSPECTED" not in (p.stdout + p.stderr):
            results.append(("DETECT: theatre reason string present", False, "not reported"))

        # --- duplicate mission id must be refused --------------------------------
        run(env, "new", "--id", "M-S3", "--intent", "dup", "--objective", "d", "--end-state", "d",
            "--tier", "T2", "--authority", "R1", "--success", "d", "--evidence", "d",
            "--schwerpunkt", "d", expect_ok=False, label="REFUSE: duplicate mission id")

        # --- R8: fingerprint counting --------------------------------------------
        run(env, "fingerprint", "--fp", "silent-failure", "--subsystem", "subsystem-x",
            "--root-cause-type", "monitoring-removed", expect_ok=True, label="ACCEPT: fingerprint #1")
        p = run(env, "fingerprint", "--fp", "silent-failure", "--subsystem", "x",
                "--root-cause-type", "monitoring-removed", expect_ok=True, label="ACCEPT: fingerprint #2")
        if "REPEATED" not in p.stdout:
            results.append(("DETECT: REPEATED on 2nd fingerprint", False, "REPEATED not reported"))

        # --- capability results must be canonical (a fuzzy value silently counted as a failure) ---
        run(env, "cap", "--id", "cap-a", "--task-class", "tc", "--result", "pass",
            expect_ok=True, label="ACCEPT: capability PASS (lowercase input canonicalised)")
        p = run(env, "status", expect_ok=True, label="status after capability")
        if "pass=1" not in p.stdout:
            results.append(("DETECT: capability counted as PASS", False, "matrix did not show pass=1"))
        run(env, "cap", "--id", "cap-b", "--task-class", "tc", "--result", "MAYBE",
            expect_ok=False, label="REFUSE: fuzzy capability result")
        run(env, "cap", "--id", "cap-c", "--task-class", "tc", "--result", "FAIL",
            "--spec-defect", "the test spec was wrong", expect_ok=False,
            label="REFUSE: free-text spec-defect")

        # --- chain integrity ------------------------------------------------------
        run(env, "status", expect_ok=True, label="status renders")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("== gs.py self-test ==")
    bad = 0
    for label, ok, msg in results:
        print(f"  [{'OK ' if ok else 'FAIL'}] {label}" + (f"   <- {msg}" if msg and not ok else ""))
        bad += 0 if ok else 1
    print(f"== {len(results) - bad}/{len(results)} expectations met ==")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
