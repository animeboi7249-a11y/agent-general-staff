#!/usr/bin/env python3
# cql-regression: gs-scheduler-guard H1
"""fixture: gs-scheduler-guard — a recurring job that cannot recur must be caught, and a healthy
schedule must be SILENT.

Mandate s20: "所有 recurring work 必須真正是 recurring. Manual fire 不得消耗 recurrence. 修復
GS-Futu-preopen-check defect." The 2026-09-19 incident: a manual fire advanced a one-shot to
`completed=1, next_run_at=None`, so the job silently never ran again.

Cases (each runs the real guard against a temp HERMES_HOME):
  1. healthy recurring GS job                 -> exit 0, no output (silent)
  2. one-shot consumed (next_run_at = None)   -> exit 1, names the job          <- teeth
  3. repeat is a string instead of a dict     -> exit 1
  4. finite repeat limit on a recurring job   -> exit 1
  5. next_run_at more than 2h in the past     -> exit 1 (STUCK)
  6. duplicate GS job names                   -> exit 1
  7. non-GS jobs are not this guard's business-> exit 0

Run: python tests/gs_scheduler_guard.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
GUARD = str(ROOT / "src" / "gs_scheduler_guard.py")

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def run(jobs: list[dict]) -> tuple[int, str]:
    tmp = Path(tempfile.mkdtemp(prefix="gs_sched_"))
    (tmp / "cron").mkdir(parents=True, exist_ok=True)
    (tmp / "cron" / "jobs.json").write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
    p = subprocess.run([PY, GUARD], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=dict(os.environ, HERMES_HOME=str(tmp)), check=False)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def job(name="GS-Futu-daily-snapshot", *, enabled=True, repeat=None, next_run="__default__",
        kind="cron") -> dict:
    now = datetime.now(timezone.utc)
    return {"id": "x", "name": name, "enabled": enabled,
            "schedule": {"kind": kind, "expr": "10 5 * * 2-6"},
            "repeat": repeat if repeat is not None else {"times": None, "completed": 3},
            "next_run_at": ((now + timedelta(hours=6)).isoformat(timespec="seconds")
                            if next_run == "__default__" else next_run)}


def main() -> int:
    rc, out = run([job()])
    check(rc == 0, f"case1 healthy job: exit={rc} out={out[:200]}")
    check(out.strip() == "", f"case1 guard must be SILENT when healthy, printed: {out[:200]}")

    rc, out = run([job(next_run=None)])
    check(rc == 1 and "no next_run_at" in out, f"case2 consumed one-shot not caught: {rc} {out[:200]}")

    rc, out = run([job(repeat="forever")])
    check(rc == 1 and "must be a dict" in out, f"case3 string repeat not caught: {rc} {out[:200]}")

    rc, out = run([job(repeat={"times": 1, "completed": 0})])
    check(rc == 1 and "finite repeat" in out, f"case4 finite repeat not caught: {rc} {out[:200]}")

    stale = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat(timespec="seconds")
    rc, out = run([job(next_run=stale)])
    check(rc == 1 and "STUCK" in out, f"case5 stuck job not caught: {rc} {out[:200]}")

    rc, out = run([job(name="GS-DUP"), job(name="GS-DUP")])
    check(rc == 1 and "DUPLICATE" in out, f"case6 duplicate name not caught: {rc} {out[:200]}")

    rc, out = run([{"id": "y", "name": "intel-daily-report", "enabled": True,
                    "schedule": {"kind": "once", "run_at": "2026-09-21T09:00:00+09:00"},
                    "repeat": {"times": 1, "completed": 1}, "next_run_at": None}])
    check(rc == 0, f"case7 non-GS job must be ignored: exit={rc} out={out[:200]}")

    # a legitimate one-shot GS job (kind=once) is NOT a recurring-integrity problem
    rc, out = run([job(name="GS-Futu-US-liquidation", kind="once", next_run="2026-09-21T22:50:00+09:00")])
    check(rc == 0, f"case8 armed one-shot must not fire the guard: exit={rc} out={out[:200]}")

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-scheduler-guard: OK — silent when healthy; caught consumed one-shot, string repeat, "
          "finite repeat, stuck next_run and duplicate names; ignored non-GS jobs and armed one-shots.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
