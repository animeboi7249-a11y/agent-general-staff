"""fixture: gs-cohort-keys -- cohort indexing + the structured shadow cohort (items 7-8).

Asserts the ADDITIVE schema: policy_version / candidate_class / evidence_class on a freeze,
rejected_alpha / rejected_n on an outcome, the cohort slice + shadow line in `ladder`, and that
events without the keys read "n/a" instead of being guessed. Isolated HERMES_HOME: the real
gs store is never touched.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERMES = ROOT
SRC = ROOT / "src"
STORE = ROOT / "store"
GS = SRC / "gs.py"
FAILS: list[str] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    print(("  PASS " if cond else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))
    if not cond:
        FAILS.append(name)


def gs(home: Path, *args: str):
    # gs.py resolves its store from GS_DIR (not HERMES_HOME) -- see tests/gs_learning_gate.py.
    # Getting this wrong writes fixture events into the REAL gs/events.jsonl (measured 2026-09-19).
    env = {**os.environ, "GS_DIR": str(home / "gs")}
    p = subprocess.run([sys.executable, str(GS), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env, check=False)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def events(home: Path) -> list[dict]:
    f = home / "gs" / "events.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def main() -> int:
    home = Path(tempfile.mkdtemp(prefix="gs-cohort-"))
    print(f"isolated HOME: {home}")
    gs(home, "init")

    # a decision WITH cohort keys, and one WITHOUT (old-style)
    rc, out = gs(home, "freeze", "--id", "D-K1", "--task-class", "NON_STATIONARY", "--policy", "P17",
                 "--regime", "high-vol", "--thesis", "value cohort entry", "--evidence-refs", "raw/api",
                 "--expected", "alpha=+5%", "--uncertainty", "+/-2", "--confidence", "0.6",
                 "--horizon", "20d", "--horizon-end", "2026-09-30", "--benchmark", "HK.02800",
                 "--chosen", "HK.00700", "--considered", "HK.00005", "--policy-version", "v1.2",
                 "--candidate-class", "value-HK-largecap", "--evidence-class", "layer1-only")
    check("K1 freeze accepted with cohort keys", rc == 0, out.strip()[:80])
    dec = [e["payload"] for e in events(home) if e["kind"] == "decision"][0]
    check("K1 policy_version stored", dec.get("policy_version") == "v1.2", str(dec.get("policy_version")))
    check("K1 candidate_class stored", dec.get("candidate_class") == "value-HK-largecap")
    check("K1 evidence_class stored", dec.get("evidence_class") == "layer1-only")

    rc, out = gs(home, "freeze", "--id", "D-K2", "--task-class", "STOCHASTIC", "--policy", "P18",
                 "--regime", "normal", "--thesis", "legacy decision", "--evidence-refs", "raw/api",
                 "--expected", "alpha=+2%", "--uncertainty", "+/-1", "--confidence", "0.5",
                 "--horizon", "20d", "--horizon-end", "2026-09-30", "--benchmark", "US.SPY",
                 "--chosen", "US.AAPL", "--considered", "US.MSFT")
    check("K2 freeze without keys still accepted (additive schema)", rc == 0)
    dec2 = [e["payload"] for e in events(home) if e["kind"] == "decision"][1]
    check("K2 missing keys are None, not invented",
          dec2.get("policy_version") is None and dec2.get("candidate_class") is None)

    # outcomes: one carrying the rejected basket (shadow), one without
    rc, out = gs(home, "outcome", "--decision", "D-K1", "--actual", "alpha=+1%",
                 "--classification", "FORECAST_ERROR", "--source", "futu_history_kline",
                 "--source-id", "kline:abcdef", "--basis", "fixture window",
                 "--rejected-alpha", "+4.60%", "--rejected-n", "7")
    check("K3 outcome accepted with shadow fields", rc == 0, out.strip()[:90])
    oc = [e["payload"] for e in events(home) if e["kind"] == "outcome"][0]
    check("K3 rejected_alpha parsed as a number", oc.get("rejected_alpha") == 4.6, str(oc.get("rejected_alpha")))
    check("K3 rejected_n parsed as an int", oc.get("rejected_n") == 7, str(oc.get("rejected_n")))
    check("K3 cohort keys inherited from the frozen decision", oc.get("candidate_class") == "value-HK-largecap")
    gs(home, "outcome", "--decision", "D-K2", "--actual", "alpha=+3%", "--classification", "FORECAST_ERROR",
       "--source", "futu_history_kline", "--source-id", "kline:beef", "--basis", "fixture window")

    rc, out = gs(home, "ladder")
    check("K4 ladder runs", rc == 0, out.strip()[:60])
    check("K4 cohort slice printed", "cohort slice" in out and "(v1.2,value-HK-largecap,layer1-only)" in out, "")
    check("K4 missing keys read n/a, not guessed", "(n/a,n/a,n/a)" in out)
    check("K4 shadow line shows the measurement", "shadow cohort" in out and "rejected_alpha=+4.60%" in out)
    check("K4 false-rejection flagged as a signal, not a promotion",
          "false-rejection SIGNAL" in out and "never auto-promote" in out, "")
    check("K4 policy without a shadow measurement says so", "n/a, not assumed" in out)

    # the shadow field must NOT be able to promote anything on its own
    rc, out = gs(home, "promote", "--policy", "P17", "--task-class", "NON_STATIONARY",
                 "--changed", "x", "--evidence", "fixture", "--review-date", "2026-10-31")
    check("K5 promotion still blocked with a single observation", rc != 0 or "REFUSED" in out or "BLOCK" in out,
          out.strip()[:70])

    legacy = [e["payload"] for e in events(home) if e["kind"] == "outcome"]
    check("K6 old-style outcome carries no rejected measurement (absent or None, never invented)",
          legacy[1].get("rejected_alpha") is None and legacy[1].get("rejected_n") is None,
          f"rejected_alpha={legacy[1].get('rejected_alpha')!r} rejected_n={legacy[1].get('rejected_n')!r}")

    print("\nRESULT: " + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
    shutil.rmtree(home, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
