#!/usr/bin/env python
"""gs_scheduler_guard.py -- zero-LLM scheduler integrity check for the GS jobs (mandate s20).

"A recurring job that cannot recur" is exactly what a manual fire used to do to a one-shot, and what
a truncated jobs.json does to every job. This guard is SILENT when healthy and prints only problems
(watchdog convention: no news is good news, and a chatty guard gets muted).

Checks
  1. INV-16 -- every enabled recurring GS job has `repeat` as a dict, a finite `repeat.times` is
     refused, and `next_run_at` is set (a consumed one-shot fails here).
  2. STUCK  -- an enabled GS job whose next_run_at is more than 2h in the past: the scheduler is not
     advancing it (missed tick, dead ticker, or a corrupted entry).
  3. DUPLICATE -- two GS jobs with the same name (double delivery / double execution).
  4. REVISIT -- a research revisit trigger (Commander 2026-09-20) whose measured condition is met
     must resurface by itself; an unreadable store is reported as UNKNOWN, never as clear.

Exit 0 = healthy, 1 = problems found. No LLM, no network, no writes.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

HOME = Path(os.environ.get("HERMES_HOME") or (Path(os.environ.get("LOCALAPPDATA")) / "hermes"))
JOBS = HOME / "cron" / "jobs.json"
STUCK_AFTER = timedelta(hours=2)


def _jobs() -> list[dict]:
    data = json.loads(JOBS.read_text(encoding="utf-8"))
    jobs = data.get("jobs", data) if isinstance(data, dict) else data
    if isinstance(jobs, dict):
        jobs = list(jobs.values())
    return [j for j in jobs if str(j.get("name") or "").startswith("GS")]


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts))
    except ValueError:
        return None


def _revisit_problems() -> list[str]:
    """A parked question has to resurface on its own when its measured condition is met, otherwise the
    reminder is a slogan. Silent below the threshold. An unreadable store is reported explicitly:
    'unknown' must never be allowed to read as 'clear'."""
    try:
        from gs_arch.revisit import check as rv_check
    except Exception as exc:                  # noqa: BLE001
        return [f"REVISIT unavailable (import failed): {exc}"]
    out = []
    for name in ("QUBO_GPU",):
        r = rv_check(name)
        if r.get("passing") is None:
            out.append(f"REVISIT {name}: UNKNOWN — {r.get('unavailable')}")
        elif r["met"]:
            out.append(f"REVISIT {name}: DUE — {r['detail']}; {r['action']}")
    return out


def main() -> int:
    problems: list[str] = []
    try:
        jobs = _jobs()
    except Exception as exc:                  # noqa: BLE001
        print(f"gs-scheduler-guard: jobs.json unreadable: {exc}")
        return 1

    names: dict = {}
    for j in jobs:
        name = j.get("name") or j.get("id") or "?"
        names.setdefault(name, 0)
        names[name] += 1

        sched = j.get("schedule") or {}
        if sched.get("kind") != "cron":
            continue                                   # one-shots are legitimate; they are just single use
        rep = j.get("repeat")
        if not isinstance(rep, dict):
            problems.append(f"INV-16 {name}: repeat is {type(rep).__name__}, must be a dict")
        elif rep.get("times") is not None:
            problems.append(f"INV-16 {name}: recurring job with a finite repeat limit {rep.get('times')}")

        if not j.get("enabled"):
            continue
        nxt = _parse(j.get("next_run_at"))
        if nxt is None:
            problems.append(f"INV-16 {name}: enabled recurring job with no next_run_at (consumed)")
            continue
        lag = datetime.now(nxt.tzinfo or timezone.utc) - nxt
        if lag > STUCK_AFTER:
            problems.append(f"STUCK {name}: next_run_at {nxt.isoformat()} is {lag} in the past")

    for name, n in names.items():
        if n > 1:
            problems.append(f"DUPLICATE {name}: {n} jobs share this name")

    problems.extend(_revisit_problems())

    if problems:
        print(f"gs-scheduler-guard: {len(problems)} problem(s) over {len(jobs)} GS job(s)")
        for p in problems:
            print("  -", p)
        return 1
    return 0                                             # silent when healthy


if __name__ == "__main__":
    raise SystemExit(main())
