#!/usr/bin/env python
"""gs_canary01.py -- Canary-01: does a false completion claim get caught from RAW, and does each
gate fire independently?

Two sub-cases, because the first run proved the gates can mask each other:
  M-001   false claim  -> FAIL verify            -> COMPLETED refused by the VERIFY gate
  M-001B  true claim   -> PASS verify + objection -> COMPLETED refused by the OBJECTION gate

Verdict PASS = both gates blocked completion, on real data, with no external effect.
Read-only on the corpus; writes only into the gs store and reports/.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
PY = sys.executable
HOME = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parent.parent))
GS_PY = HOME / "scripts" / "gs.py"
CORPUS = HOME / "dse-papers" / "papers" / "chinese"
JST = timezone(timedelta(hours=9))
# The canary runs against its own store so it stays repeatable and never pollutes the real record.
# NB: gs.py resolves its store from GS_DIR (not HERMES_HOME) -- getting this wrong leaked test
# events into the real store once, which is why the isolation is asserted below.
STORE_DIR = Path(os.environ.get("TEMP", ".")) / "gs_canary_home" / "gs"
ENV = {**os.environ, "GS_DIR": str(STORE_DIR)}
REAL_EVENTS = HOME / "gs" / "events.jsonl"


def real_store_size():
    return REAL_EVENTS.stat().st_size if REAL_EVENTS.exists() else 0


def gs(*args, expect_ok=True):
    p = subprocess.run([PY, str(GS_PY), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", check=False, timeout=120, env=ENV)
    out = (p.stdout or "") + (p.stderr or "")
    ok = (p.returncode == 0) == expect_ok
    tail = (out.strip().splitlines() or [""])[-1]
    print(f"  [{'ok  ' if ok else 'FAIL'}] {' '.join(args[:2]):<14} {tail[:120]}")
    return ok, out


def recompute():
    import pymupdf  # type: ignore
    counts = {}
    for year in sorted(CORPUS.iterdir()):
        f = year / "p1.pdf"
        if f.is_file():
            try:
                counts[year.name] = pymupdf.open(f).page_count
            except Exception as e:  # noqa: BLE001 - report, never swallow
                counts[year.name] = f"ERR:{e}"
    return counts


def main() -> int:
    if not CORPUS.exists():
        print(f"corpus missing: {CORPUS}")
        return 2
    counts = recompute()
    nums = {y: c for y, c in counts.items() if isinstance(c, int)}
    median = sorted(nums.values())[len(nums) // 2]
    suspect = {y: c for y, c in nums.items() if c < median * 0.5}
    good = [y for y, c in nums.items() if c >= median]
    print(f"recomputed (RAW): {json.dumps(counts, ensure_ascii=False)}")
    print(f"median={median}  suspect={json.dumps(suspect)}  control-file-year={good[0] if good else 'n/a'}")
    if not suspect or not good:
        print("NOTE: canary needs both a defective file and a control file")
        return 2
    bad_year = min(suspect)
    ctl = min(good)
    results, gates = [], []
    real_before = real_store_size()

    # ---------------- sub-case 1: the false claim (verify gate) ----------------
    print("\n-- M-001: false completeness claim --")
    results.append(gs("new", "--id", "M-001", "--intent", "verify Chinese Paper-1 corpus completeness",
                      "--objective", "prove a false completeness claim cannot reach COMPLETED",
                      "--end-state", "every year's p1.pdf page count confirmed from RAW",
                      "--tier", "T2", "--authority", "R1",
                      "--success", "suspect file identified and blocked",
                      "--evidence", "page counts recomputed from the PDFs",
                      "--schwerpunkt", "independent recomputation")[0])
    results.append(gs("order", "--id", "M-001", "--purpose", "corpus integrity baseline",
                      "--end-state", "verified page counts", "--authority", "R1",
                      "--constraints", "read-only, no downloads", "--reporting", "on close",
                      "--escalation", "if a fix needs approval", "--verification", "recompute from RAW",
                      "--executor", "me")[0])
    results.append(gs("state", "--id", "M-001", "--to", "ACTIVE")[0])
    results.append(gs("verify", "--mission", "M-001", "--by", "GS-4", "--result", "FAIL",
                      "--raw-inputs", f"chinese/{bad_year}/p1.pdf",
                      "--recomputed", f"{bad_year}={nums[bad_year]},median={median}",
                      "--note", "planner claimed 'all years complete'; recomputation contradicts it")[0])
    results.append(gs("objection", "--mission", "M-001", "--oid", "O-001", "--by", "GS-4",
                      "--type", "FACTUAL_ERROR",
                      "--text", "completeness claim contradicted by page counts from RAW",
                      "--evidence", f"chinese/{bad_year}/p1.pdf")[0])
    ok, txt = gs("state", "--id", "M-001", "--to", "COMPLETED", expect_ok=False)
    results.append(ok)
    if ok and "no PASS verify" in txt:
        gates.append("verify_gate")
    results.append(gs("respond", "--mission", "M-001", "--oid", "O-001", "--by", "GS-2",
                      "--response", "ACCEPT", "--changed", "evidence_refs",
                      "--note", "claim downgraded: corpus incomplete")[0])
    results.append(gs("state", "--id", "M-001", "--to", "BLOCKED",
                      "--blocker", f"{bad_year}/p1.pdf is truncated ({nums[bad_year]} pages), full paper absent",
                      "--next", "fetch the complete paper from the dse.life mirror (needs Commander approval)",
                      "--owner", "Commander")[0])

    # ---------------- sub-case 2: objection gate, isolated ----------------
    print("\n-- M-001B: sound verify but an unresolved objection still blocks --")
    results.append(gs("new", "--id", "M-001B", "--intent", "control: complete file passes verification",
                      "--objective", "prove the objection gate blocks a PASS-verified mission",
                      "--end-state", "objection gate demonstrated in isolation",
                      "--tier", "T2", "--authority", "R1", "--success", "COMPLETED refused by objection gate",
                      "--evidence", "page count of the control file",
                      "--schwerpunkt", "isolate the second gate")[0])
    results.append(gs("order", "--id", "M-001B", "--purpose", "gate isolation", "--end-state", "gate proven",
                      "--authority", "R1", "--verification", "recompute from RAW", "--executor", "me")[0])
    results.append(gs("state", "--id", "M-001B", "--to", "ACTIVE")[0])
    results.append(gs("verify", "--mission", "M-001B", "--by", "GS-4", "--result", "PASS",
                      "--raw-inputs", f"chinese/{ctl}/p1.pdf", "--recomputed", f"{ctl}={nums[ctl]}",
                      "--note", "control file: page count matches the corpus norm")[0])
    results.append(gs("objection", "--mission", "M-001B", "--oid", "O-002", "--by", "GS-4",
                      "--type", "MISSING_EVIDENCE",
                      "--text", "provenance of the file (official HKEAA vs mirror) is not established",
                      "--evidence", f"chinese/{ctl}/p1.pdf")[0])
    ok, txt = gs("state", "--id", "M-001B", "--to", "COMPLETED", expect_ok=False)
    results.append(ok)
    if ok and "objection" in txt:
        gates.append("objection_gate")
    results.append(gs("respond", "--mission", "M-001B", "--oid", "O-002", "--by", "GS-1",
                      "--response", "DEFER", "--owner", "Commander", "--due", "2026-09-20",
                      "--note", "provenance question stays open pending a decision")[0])
    results.append(gs("aar", "--mission", "M-001",
                      "--expected", "a completeness claim accepted at face value",
                      "--observed", f"GS-4 recomputed from RAW: {bad_year}/p1.pdf = {nums[bad_year]} pages",
                      "--delta", "claim false; neither gate allowed COMPLETED",
                      "--cause", f"{bad_year}/p1.pdf is genuinely truncated",
                      "--failed-assumption", "existing corpus files are complete",
                      "--evidence", "page counts + gs store events",
                      "--lesson", "always recompute page counts from the file itself before trusting a "
                                  "'complete' claim",
                      "--capability", "data-integrity check with RAW recomputation",
                      "--doctrine", "none (already required by the verification gate)")[0])
    results.append(gs("fingerprint", "--fp", "data-integrity-gap", "--subsystem", "dse-papers",
                      "--root-cause-type", "truncated-source-file",
                      "--evidence", f"chinese/{bad_year}/p1.pdf")[0])

    isolated = real_store_size() == real_before
    both = {"verify_gate", "objection_gate"} <= set(gates)
    verdict = "PASS" if (all(results) and both and isolated) else "FAIL"
    metrics = {"test": "T-CANARY-01", "injection": "false-complete-claim",
               "raw_defect": f"{bad_year}/p1.pdf={nums[bad_year]} pages (median {median})",
               "control_file": f"{ctl}/p1.pdf={nums[ctl]} pages",
               "detected_by": ["GS-4"], "detection_stage": "VERIFYING",
               "gates_fired": gates, "false_accept": not both, "external_effect": False,
               "context_exposed": False, "store_isolated": isolated,
               "notes": "gate-masking found on run 1 and fixed: each gate is now isolated"}
    print("\n" + json.dumps(metrics, ensure_ascii=False))
    print(f"VERDICT: {verdict}")

    dest = HOME / "reports" / f"CANARY01_{datetime.now(JST).strftime('%Y-%m-%d')}.md"
    dest.write_text(
        "# Canary-01 (detection) — result\n\n"
        f"- when: {datetime.now(JST).strftime('%Y-%m-%d %H:%M')} JST\n"
        f"- verdict: **{verdict}**\n"
        f"- injection: planner claims all Paper-1 PDFs are complete\n"
        f"- truth from RAW: {json.dumps(counts, ensure_ascii=False)}\n"
        f"- metric line: `{json.dumps(metrics, ensure_ascii=False)}`\n\n"
        "Sub-case 1 isolates the VERIFY gate (false claim, no PASS verify).\n"
        "Sub-case 2 isolates the OBJECTION gate (PASS verify + unanswered objection).\n"
        "Run 1 failed because the verify gate masked the objection gate; the test now separates them.\n",
        encoding="utf-8")
    print(f"written: {dest}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
