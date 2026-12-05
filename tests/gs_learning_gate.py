#!/usr/bin/env python3
# cql-regression: gs-learning-gate H1
"""Regression fixture for gs-learning-gate/H1 -- a market result must not become a lesson.

Confirmed design gap (2026-09-19, Commander's spec via GPT): the GS had an AAR and a fingerprint
counter but nothing that made a result judgeable, so "single outcome -> explanation -> rule change"
was structurally possible. This fixture drives the REAL CLI against an isolated store and asserts the
gates that block it:

  1. a FREEZE is refused unless the expectation contains a measurable number (an unmeasurable
     expectation cannot be scored later, so it is refused while it can still be fixed)
  2. an OUTCOME is refused unless it links to a frozen decision, names its RAW source + external id,
     and gives a basis; classification=UNKNOWN may NOT carry a cause
  3. forecast_error = actual - expected is computed, not asserted
  4. PROMOTION is refused below the cohort bar, refused when the cohort is all-wins/all-losses, and
     allowed only once the cohort has both outcomes and (for non-stationary) >=2 regimes
  5. a DETERMINISTIC task may promote on a single case -- the evidence rule is per task class
  6. DEMOTION always works (a ladder that only goes up is not a ladder)

Teeth: point GS_LEARNING at a copy of gs.py with the all-wins/all-losses blocker removed -> the
"only wins" refusal below must stop firing.
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile

DEFAULT = pathlib.Path(
    os.path.join(os.environ.get("HERMES_HOME", r"HERMES_HOME"),
                 "scripts", "gs.py"))
TARGET = pathlib.Path(os.environ.get("GS_LEARNING", str(DEFAULT)))

FREEZE = ("freeze", "--id", "D-1", "--task-class", "NON_STATIONARY", "--policy", "P-T", "--regime", "normal",
          "--thesis", "cheap large-cap value with no catalyst priced in", "--evidence-refs", "ir.json",
          "--expected", "alpha=+5%", "--uncertainty", "-2..+12", "--confidence", "0.6",
          "--horizon", "20 trading days", "--benchmark", "HK.02800", "--chosen", "HK.X", "--considered", "HK.Y")


def run(store, *argv):
    env = dict(os.environ, GS_DIR=str(store / "gs"))
    p = subprocess.run([sys.executable, str(TARGET), *argv], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", check=False, env=env, timeout=120)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def outcome_args(dec, actual, classification, source_id="futu-kline-2026-09-01", cause=None):
    args = ["outcome", "--decision", dec, "--actual", actual, "--source", "futu_history_kline",
            "--source-id", source_id, "--classification", classification,
            "--basis", "recomputed from RAW daily bars"]
    if cause:
        args += ["--cause", cause]
    return args


def main() -> int:
    if not TARGET.exists():
        print(f"FAIL: target not found: {TARGET}")
        return 1
    fails = []
    with tempfile.TemporaryDirectory(prefix="cql_reg_learn_") as tmp:
        store = pathlib.Path(tmp)

        # 1) unmeasurable expectation -> refused
        rc, out = run(store, "freeze", "--id", "D-BAD", "--task-class", "STOCHASTIC", "--policy", "P-T",
                      "--regime", "normal", "--thesis", "t", "--evidence-refs", "f", "--expected",
                      "make good returns", "--uncertainty", "wide", "--confidence", "0.6", "--horizon", "20d",
                      "--benchmark", "HK.02800", "--chosen", "A", "--considered", "B")
        if rc != 2 or "number" not in out:
            fails.append(f"an unmeasurable expectation was frozen: rc={rc} {out.strip()[:140]}")

        # 2) a real freeze
        rc, out = run(store, *FREEZE)
        if rc != 0:
            fails.append(f"the valid freeze was refused: rc={rc} {out.strip()[:200]}")

        # 3) outcome gates
        rc, out = run(store, *outcome_args("D-NOPE", "alpha=+1%", "FORECAST_ERROR"))
        if rc != 2 or "frozen decision" not in out:
            fails.append(f"an outcome without a frozen decision was accepted: rc={rc}")
        rc, out = run(store, *outcome_args("D-1", "alpha=+1%", "UNKNOWN", cause="rates went up"))
        if rc != 2 or "must NOT carry a cause" not in out:
            fails.append(f"UNKNOWN with an invented cause was accepted: rc={rc}")
        rc, out = run(store, "outcome", "--decision", "D-1", "--actual", "alpha=+1%", "--source", "api",
                      "--classification", "VARIANCE", "--basis", "x")
        if rc != 2:
            fails.append(f"an outcome without a source-id was accepted: rc={rc}")

        # 4) forecast_error is computed: expected +5, actual +1 -> -4
        rc, out = run(store, *outcome_args("D-1", "alpha=+1%", "FORECAST_ERROR"))
        if rc != 0 or "-4.0" not in out:
            fails.append(f"forecast_error was not computed: rc={rc} {out.strip()[:160]}")

        # 5) promotion refused below the cohort bar
        rc, out = run(store, "promote", "--policy", "P-T", "--changed", "position_size 5->6",
                      "--review-date", "2026-12-31")
        if rc != 2 or "cohort n=1" not in out:
            fails.append(f"promotion below the cohort bar was allowed: rc={rc} {out.strip()[:160]}")

        # 6) the same cohort sits in ONE regime -> refused on the regime rule
        for i in (2, 3):
            run(store, *(FREEZE[:2] + (f"D-{i}",) + FREEZE[3:]))
            run(store, *outcome_args(f"D-{i}", "alpha=+9%", "VARIANCE", source_id=f"kline-{i}"))
        rc, out = run(store, "promote", "--policy", "P-T", "--changed", "x", "--review-date", "2026-12-31")
        if rc != 2 or "regime" not in out:
            fails.append(f"a one-regime non-stationary cohort was promoted: rc={rc} {out.strip()[:220]}")

        # 6b) an all-wins cohort is refused on its own rule (separate policy, stochastic)
        for i in (1, 2, 3):
            run(store, "freeze", "--id", f"W-{i}", "--task-class", "STOCHASTIC", "--policy", "P-W",
                "--regime", "normal", "--thesis", "t", "--evidence-refs", "f", "--expected", "alpha=+5%",
                "--uncertainty", "-2..+12", "--confidence", "0.6", "--horizon", "20d",
                "--benchmark", "HK.02800", "--chosen", "A", "--considered", "B")
            run(store, *outcome_args(f"W-{i}", "alpha=+9%", "VARIANCE", source_id=f"wk-{i}"))
        rc, out = run(store, "promote", "--policy", "P-W", "--changed", "x", "--review-date", "2026-12-31")
        if rc != 2 or "only wins or only losses" not in out:
            fails.append(f"an all-wins cohort was promoted: rc={rc} {out.strip()[:220]}")

        # 7) add a loss in a DIFFERENT regime -> the bar is met
        run(store, *(FREEZE[:2] + ("D-4",) + FREEZE[3:]))
        run(store, "outcome", "--decision", "D-4", "--actual", "alpha=-6%", "--source", "futu_history_kline",
            "--source-id", "kline-4", "--classification", "VARIANCE", "--basis", "recomputed")
        # D-4's regime field is 'normal' (copied), so give the cohort a second regime explicitly
        run(store, "freeze", "--id", "D-5", "--task-class", "NON_STATIONARY", "--policy", "P-T",
            "--regime", "high-vol", "--thesis", "t", "--evidence-refs", "f", "--expected", "alpha=+4%",
            "--uncertainty", "-3..+9", "--confidence", "0.6", "--horizon", "20d", "--benchmark", "HK.02800",
            "--chosen", "A", "--considered", "B")
        run(store, *outcome_args("D-5", "alpha=+2%", "VARIANCE", source_id="kline-5"))
        rc, out = run(store, "ladder")
        if rc != 0 or "P-T" not in out or "forecast_bias" not in out:
            fails.append(f"ladder did not render the cohort: {out.strip()[:200]}")

        rc, out = run(store, "promote", "--policy", "P-T", "--changed", "position_size 5->6",
                      "--review-date", "2026-12-31")
        if rc != 0 or "L0 -> L1" not in out:
            fails.append(f"a met evidence bar still refused promotion: rc={rc} {out.strip()[:240]}")

        # 8) deterministic task: a single case may promote
        run(store, "freeze", "--id", "D-DET", "--task-class", "DETERMINISTIC", "--policy", "P-DET",
            "--regime", "n/a", "--thesis", "t", "--evidence-refs", "f", "--expected", "ok=1",
            "--uncertainty", "0", "--confidence", "0.9", "--horizon", "1", "--benchmark", "n/a",
            "--chosen", "A", "--considered", "B")
        run(store, *outcome_args("D-DET", "ok=1", "EXECUTION_DEVIATION"))
        rc, out = run(store, "promote", "--policy", "P-DET", "--task-class", "DETERMINISTIC",
                      "--changed", "rule added", "--review-date", "2026-12-31")
        if rc != 0:
            fails.append(f"a deterministic task could not promote on one case: rc={rc} {out.strip()[:200]}")

        # 9) demotion always works
        rc, out = run(store, "demote", "--policy", "P-T", "--reason", "regime changed", "--review-date",
                      "2026-12-31")
        if rc != 0 or "L1 -> L0" not in out:
            fails.append(f"demotion failed: rc={rc} {out.strip()[:160]}")

        store_file = store / "gs" / "events.jsonl"
        kinds = {}
        if store_file.exists():
            for ln in store_file.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    k = json.loads(ln)["kind"]
                    kinds[k] = kinds.get(k, 0) + 1
        for want in ("decision", "outcome", "promotion", "demotion"):
            if not kinds.get(want):
                fails.append(f"no {want!r} event was written: {kinds}")

    if fails:
        print("FAIL: GS learning gate regression")
        for f in fails:
            print("  - " + f)
        return 1
    print("PASS: unmeasurable expectations are refused, outcomes must link to a frozen forecast,")
    print("      forecast error is computed, promotion needs a mixed cohort per task class, demotion works")
    return 0


if __name__ == "__main__":
    sys.exit(main())
