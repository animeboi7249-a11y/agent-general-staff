#!/usr/bin/env python3
"""Run the regression fixtures that are self-contained in this repo.

Some fixtures were written against the original deployment tree (broker executor,
scheduler files, an external `futu_gs_executor` module). Those are shipped as
reference and reported as DEPLOYMENT-BOUND instead of being silently skipped.

Usage:  python tests/run_all.py [-v]
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
STORE = ROOT / "store"

# fixtures that require the deployment tree (broker path / external modules)
DEPLOYMENT_BOUND = {
    "gs_auto_execute_failclosed.py": "imports futu_gs_executor (deployment module)",
    "gs_arch_integration.py": "drives an external executor command",
    "gs_cohort_keys.py": "expects <tmp>/gs/events.jsonl deployment layout",
    "gs_scheduler_guard.py": "reads deployment scheduler state files",
}


def main() -> int:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["GS_DIR"] = str(STORE)
    env["GS_ARCH_DIR"] = str(STORE / "arch")

    verbose = "-v" in sys.argv
    passed, failed, skipped = [], [], []
    for test in sorted((ROOT / "tests").glob("gs*.py")):
        name = test.name
        if name in DEPLOYMENT_BOUND:
            skipped.append((name, DEPLOYMENT_BOUND[name]))
            continue
        r = subprocess.run([sys.executable, str(test)], env=env,
                           capture_output=True, text=True, timeout=300)
        if r.returncode == 0:
            passed.append(name)
            if verbose:
                print(f"PASS {name}")
        else:
            tail = (r.stdout or r.stderr).strip().splitlines()[-1:] or [""]
            failed.append((name, tail[0][:120]))
            print(f"FAIL {name}: {tail[0][:120]}")

    print()
    print(f"passed: {len(passed)}  failed: {len(failed)}  deployment-bound: {len(skipped)}")
    for name, why in skipped:
        print(f"  SKIP {name} — {why}")
    for name, why in failed:
        print(f"  FAIL {name} — {why}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
