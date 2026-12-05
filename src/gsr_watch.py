#!/usr/bin/env python
"""Monitor for the GS-R red team: deterministic digest of the newest claim-bearing artefacts.

Cron runs monitor scripts with no arguments, so this lives in its own file. Identical output to the
previous tick skips the agent run entirely (zero cost). Deliberately NO timestamps and no event
counts -- both change every tick and would make the gate fire constantly.
"""
import json
import os
from pathlib import Path

HOME = Path(os.environ["LOCALAPPDATA"]) / "hermes"
TRADING = HOME / "gs" / "trading"
EVENTS = HOME / "gs" / "events.jsonl"

lines = []
coas = sorted(p.name for p in TRADING.glob("coa_*.md"))
lines.append("coa=" + (coas[-1] if coas else "none"))
briefs = sorted(p.name for p in TRADING.glob("brief_*.md"))
lines.append("brief=" + (briefs[-1] if briefs else "none"))
policies = sorted(p.name for p in (HOME / "gs" / "policies").glob("*.md"))
lines.append("policies=" + ",".join(policies))
# Last verify + last mission state, without timestamps: a new verification or a state change is the
# kind of event that creates a fresh claim worth attacking.
last_verify = ""
last_state = ""
if EVENTS.exists():
    for ln in EVENTS.read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip():
            continue
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if e.get("kind") == "verify":
            p = e.get("payload", {})
            last_verify = f"{p.get('mission')}:{p.get('result')}"
        elif e.get("kind") == "transition":
            p = e.get("payload", {})
            last_state = f"{p.get('id')}:{p.get('to')}"
lines.append("verify=" + (last_verify or "none"))
lines.append("state=" + (last_state or "none"))
print("\n".join(lines))
