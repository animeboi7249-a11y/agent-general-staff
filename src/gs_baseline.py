#!/usr/bin/env python
"""gs_baseline.py -- Step 0: measure the 5 pre-reform baselines from EXISTING logs.

Read-only. Touches nothing. Writes reports/GS_BASELINE_<date>.md and prints a summary.

Metrics (the design's Step 0 list):
    M1 task completion rate        <- cron/executions.db
    M2 false-DONE rate (reopened)  <- kanban.db status history (fallback: UNKNOWN)
    M3 rework count                <- cql/records.jsonl failure/resolve events
    M4 Commander interventions     <- UNKNOWN (no mechanical source yet; gs store starts counting)
    M5 time-to-verify (median)     <- cql/records.jsonl task_new -> last dod/verify/close

Rule: a metric with no usable source is reported as UNKNOWN with the reason. No invention.
"""
from __future__ import annotations

import json
import os
import sqlite3
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HOME = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parent.parent))
JST = timezone(timedelta(hours=9))
WINDOW_DAYS = 30
NOW = datetime.now(JST)
CUTOFF = NOW - timedelta(days=WINDOW_DAYS)


def ts_of(v):
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=JST)
    except ValueError:
        return None


out: list[str] = []
notes: list[str] = []


def line(s=""):
    print(s)
    out.append(s)


def table_cols(con, t):
    return [r[1] for r in con.execute(f"PRAGMA table_info({t})")]


def tables(con):
    return [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]


# ---------------------------------------------------------------- M1
def m1_completion():
    db = HOME / "cron/executions.db"
    if not db.exists():
        return None, "no cron/executions.db"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cols = table_cols(con, "executions")
    rows = list(con.execute(f"SELECT {','.join(c for c in ('status','started_at','finished_at') if c in cols)} FROM executions"))
    idx = {c: i for i, c in enumerate([c for c in ('status', 'started_at', 'finished_at') if c in cols])}
    recent = [r for r in rows if (ts_of(r[idx['started_at']]) if 'started_at' in idx else None) is None
              or ts_of(r[idx['started_at']]) >= CUTOFF]
    counts = {}
    for r in recent:
        counts[r[idx['status']]] = counts.get(r[idx['status']], 0) + 1
    con.close()
    done = counts.get("completed", 0)
    failed = counts.get("failed", 0) + counts.get("error", 0) + counts.get("timeout", 0)
    denom = done + failed
    rate = (done / denom * 100) if denom else None
    return {"window_days": WINDOW_DAYS, "status_counts": counts, "rate_pct": round(rate, 1) if rate else None,
            "n": denom}, None


# ---------------------------------------------------------------- M2
def m2_false_done():
    db = HOME / "kanban.db"
    if not db.exists():
        return None, "no kanban.db"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    tl = tables(con)
    if "tasks" not in tl:
        con.close()
        return None, f"kanban.db has no 'tasks' table (tables: {', '.join(tl[:6])})"
    cols = table_cols(con, "tasks")
    con.close()
    return None, ("kanban tasks columns: " + ",".join(cols[:12]) +
                  " -- no mechanical done->reopen history found, needs a status-event table")


# ---------------------------------------------------------------- M3 / M5
def cql_metrics():
    p = HOME / "cql/records.jsonl"
    if not p.exists():
        return None, None, "no cql/records.jsonl"
    kinds, per_task = {}, {}
    bad = 0
    with p.open("r", encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            ln = ln.strip()
            if not ln:
                continue
            try:
                e = json.loads(ln)
            except (json.JSONDecodeError, ValueError):
                bad += 1
                continue
            kinds[e.get("kind")] = kinds.get(e.get("kind"), 0) + 1
            per_task.setdefault(e.get("task_id"), []).append(e)
    rework = kinds.get("failure", 0) + kinds.get("resolve", 0)
    spans = []
    for evs in per_task.values():
        t0 = ts_of(evs[0].get("ts"))
        ends = [ts_of(e["ts"]) for e in evs if e.get("kind") in ("close", "verify", "actual", "dod_run")]
        ends = [t for t in ends if t]
        if t0 and ends:
            spans.append((max(ends) - t0).total_seconds() / 60.0)
    return ({"kinds": kinds, "rework": rework, "records": sum(kinds.values()), "malformed_lines": bad},
            {"n": len(spans), "median_min": round(statistics.median(spans), 1) if spans else None},
            None)


def main() -> int:
    line(f"# GS Step 0 — Baseline  ({NOW.strftime('%Y-%m-%d %H:%M')} JST, window = last {WINDOW_DAYS} days)")
    line()
    line("Read-only measurement from existing logs. No system was changed.")
    line()

    line("## M1 — Task completion rate (cron executions)")
    m1, err = m1_completion()
    if m1:
        line(f"- n = {m1['n']} executions; status counts: {m1['status_counts']}")
        line(f"- **completion rate = {m1['rate_pct']}%**")
    else:
        line(f"- UNKNOWN ({err})")
    line()

    line("## M2 — false-DONE rate (completed then reopened)")
    m2, err2 = m2_false_done()
    if m2:
        line(f"- {m2}")
    else:
        line(f"- **UNKNOWN** ({err2})")
        notes.append("M2 needs a kanban status-event history (or the gs store) before it can be measured.")
    line()

    cm, m5, err3 = cql_metrics()
    line("## M3 — rework count (CQL ledger)")
    if cm:
        line(f"- ledger records scanned: {cm['records']} (malformed lines: {cm['malformed_lines']})")
        line(f"- **rework events (failure+resolve) = {cm['rework']}**")
        top = sorted(cm["kinds"].items(), key=lambda x: -x[1])[:8]
        line(f"- event mix: {', '.join(f'{k}={v}' for k, v in top)}")
    else:
        line(f"- UNKNOWN ({err3})")
    line()

    line("## M4 — Commander interventions (times you had to decide)")
    line("- **UNKNOWN** — no mechanical source exists in the current logs.")
    notes.append("M4 becomes measurable only from the gs store forward (every escalation record carries a "
                 "commander_decision line). Retrospective counting is impossible; do not guess.")
    line()

    line("## M5 — time-to-verify (CQL: task_new -> last dod/verify/close)")
    if m5:
        line(f"- n = {m5['n']} tasks; **median = {m5['median_min']} min**")
    else:
        line("- UNKNOWN (no matching records)")
    line()

    line("## Reading of the baseline")
    line("- These are the numbers every future GS claim is measured against. Until a metric has a source,")
    line("  any \"improvement\" claim about it is unfalsifiable — hence UNKNOWN is reported as UNKNOWN.")
    line("- Small-n caveat: cron executions counts include silent/empty runs; it measures SCHEDULER health,")
    line("  not mission value. Do not present it as 'work completed'.")
    line()

    line("## Open measurement gaps (carried forward)")
    for n in notes:
        line(f"- {n}")

    dest = HOME / "reports" / f"GS_BASELINE_{NOW.strftime('%Y-%m-%d')}.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"\nwritten: {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
