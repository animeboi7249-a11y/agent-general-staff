#!/usr/bin/env python3
# cql-regression: gs-redteam-engine H1
"""Regression fixture for gs-redteam-engine/H1 -- the GS red team's verdict must be computed, not argued.

Design copied from scripts/intel_dept/int_05_red_team.py: the model proposes CHECKS, never a verdict;
a check that did not EXECUTE makes the whole report void; refutations are counted by INDEPENDENT SOURCE
CLASS, and the numeric penalty is applied in code. Two properties are load-bearing and are asserted here:

  * independence is per SOURCE CLASS, not per check -- three refuting checks drawn from two source
    classes is WEAKENED, never DEBUNKED (otherwise "3 sources" can mean one source read three times);
  * a claim nobody could refute does NOT get stronger (UNTESTED caps confidence at 0.50), and a
    type-P (predictive/policy) claim can NEVER be CONFIRMED by a red team.

Teeth: point GS_REDTEAM at a copy of gs.py whose refutation count uses a LIST instead of a SET of
source classes -> case 4 below must fail.
"""

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

DEFAULT = pathlib.Path(
    os.path.join(os.environ.get("HERMES_HOME", r"HERMES_HOME"),
                 "scripts", "gs.py"))
TARGET = pathlib.Path(os.environ.get("GS_REDTEAM", str(DEFAULT)))


def chk(source_class, result, executed=True):
    return {"source_class": source_class, "kind": "recompute", "executed": executed,
            "command": "python -c ...", "output_hash": "0" * 16, "result": result}


def load_target():
    spec = importlib.util.spec_from_file_location("gs_under_test", TARGET)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cli(env_home, *argv):
    env = dict(os.environ, GS_DIR=str(pathlib.Path(env_home) / "gs"))
    p = subprocess.run([sys.executable, str(TARGET), *argv], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", check=False, env=env, timeout=120)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main() -> int:
    if not TARGET.exists():
        print(f"FAIL: target not found: {TARGET}")
        return 1
    fails = []
    mod = load_target()

    # --- pure engine: both directions + the independence rule ------------------------------------
    cases = [
        ("no refutation caps at 0.50", "F", 0.80, [chk("gs-store", "inconclusive")],
         None, None, "UNTESTED", 0.50),
        ("one refuting class weakens", "F", 0.80, [chk("api", "refuted")],
         None, None, "WEAKENED", 0.40),
        ("two refuting classes weaken", "F", 0.80, [chk("api", "refuted"), chk("ledger", "refuted")],
         None, None, "WEAKENED", 0.40),
        ("3 refutations in only 2 CLASSES is NOT a debunk", "F", 0.80,
         [chk("api", "refuted"), chk("api", "refuted"), chk("ledger", "refuted")],
         None, None, "WEAKENED", 0.40),
        ("3 independent classes debunk", "F", 0.80,
         [chk("api", "refuted"), chk("ledger", "refuted"), chk("fixture", "refuted")],
         None, None, "DEBUNKED", 0.0),
        ("type F with 3 corroborating classes confirms gently", "F", 0.80,
         [chk("api", "corroborated"), chk("ledger", "corroborated"), chk("fixture", "corroborated")],
         None, None, "CONFIRMED", 0.84),
        ("type P is never confirmed, and gets NO confidence adjustment (the future was not measured)",
         "P", 0.80,
         [chk("api", "corroborated"), chk("ledger", "corroborated"), chk("fixture", "corroborated")],
         "alpha < 0 over 20 trading days", "2026-10-17", "FALSIFICATION_DEFINED", 0.80),
        ("a refuted PREMISE still weakens a plan", "P", 0.80, [chk("raw-file", "refuted")],
         "alpha < 0 over 20 trading days", "2026-10-17", "WEAKENED", 0.40),
        ("type P can be debunked", "P", 0.80,
         [chk("api", "refuted"), chk("ledger", "refuted"), chk("fixture", "refuted")],
         "alpha < 0 over 20 trading days", "2026-10-17", "DEBUNKED", 0.0),
    ]
    for label, ctype, original, checks, fals, rdate, want_verdict, want_conf in cases:
        got = mod.rt_engine(ctype, original, checks, fals, rdate)
        if got["verdict"] != want_verdict or abs(got["adjusted_confidence"] - want_conf) > 1e-9:
            fails.append(f"{label}: got {got['verdict']}@{got['adjusted_confidence']}, "
                         f"want {want_verdict}@{want_conf}")

    # --- refusals through the real CLI (isolated store) ------------------------------------------
    with tempfile.TemporaryDirectory(prefix="cql_reg_rt_") as tmp:
        home = pathlib.Path(tmp)
        mod.init_store(home) if hasattr(mod, "init_store") else None
        good = [chk("api", "refuted"), chk("ledger", "refuted")]
        paths = {"good": home / "good.json", "prose": home / "prose.json", "empty": home / "empty.json"}
        paths["good"].write_text(json.dumps(good), encoding="utf-8")
        paths["prose"].write_text(json.dumps([chk("api", "refuted", executed=False)]), encoding="utf-8")
        paths["empty"].write_text("[]", encoding="utf-8")

        base = ("redteam", "--claim-id", "C-1", "--claim-type", "F", "--original", "0.8")

        rc, out = cli(home, *base, "--checks", str(paths["prose"]))
        if rc != 2 or "VOID" not in out:
            fails.append(f"an unexecuted check did not void the report: rc={rc} out={out.strip()[:160]}")

        rc, out = cli(home, *base, "--checks", str(paths["empty"]))
        if rc != 2:
            fails.append(f"an empty check list was accepted: rc={rc}")

        rc, out = cli(home, "redteam", "--claim-id", "C-P", "--claim-type", "P", "--original", "0.8",
                      "--checks", str(paths["good"]))
        if rc != 2 or "falsification" not in out:
            fails.append(f"a type-P claim without a falsification condition was accepted: rc={rc}")

        rc, out = cli(home, *base, "--checks", str(paths["good"]), "--subject", "test claim")
        if rc != 0 or "WEAKENED" not in out:
            fails.append(f"the valid attack did not record WEAKENED: rc={rc} out={out.strip()[:160]}")

        store = home / "gs" / "events.jsonl"
        if not store.exists():
            fails.append("no event was written to the isolated store")
        else:
            ev = [json.loads(ln) for ln in store.read_text(encoding="utf-8").splitlines() if ln.strip()]
            rt = [e for e in ev if e.get("kind") == "redteam_attack"]
            if len(rt) != 1 or rt[0]["payload"].get("verdict") != "WEAKENED":
                fails.append(f"stored verdict is wrong: {rt}")
            elif not rt[0]["payload"].get("check_hashes"):
                fails.append("stored report has no check hashes")

    if fails:
        print("FAIL: GS red-team engine regression")
        for f in fails:
            print("  - " + f)
        return 1
    print("PASS: verdicts are computed (0.50 cap / x0.5 / 0.0), independence is per SOURCE CLASS,")
    print("      type-P can never be confirmed, and an unexecuted check voids the report")
    return 0


if __name__ == "__main__":
    sys.exit(main())
