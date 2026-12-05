#!/usr/bin/env python3
# cql-regression: gs-arch-learning H1
"""fixture: gs-arch-learning — the learning ladder mirrored into the policy layer must clamp DOWN.

Mandate s11-s13. A mirror that can only overstate is worse than no mirror.

Asserts:
  * freeze alone            -> OBSERVATION (nothing measured);
  * freeze + 1 outcome      -> PATTERN at most, NEVER POLICY_EVIDENCE (n<3)   <- teeth;
  * 3 outcomes, mixed signs -> POLICY_EVIDENCE;
  * a promote claim without out-of-sample is REFUSED by the contract and mirrored as CANDIDATE with the
    refusal text kept on the record;
  * a demote is mirrored as DEMOTED with its review date;
  * re-running the sync appends nothing (idempotent).

Isolated store; the real gs/arch and gs/events.jsonl are never touched.
Run: python tests/gs_arch_learning.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch import ArchStore
from gs_arch.learning import derive, sync_policy_layer

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def ev(kind: str, **p) -> dict:
    return {"ts": "2026-09-20T21:00:00+09:00", "kind": kind, "payload": p}


def freeze(pid="P-17") -> dict:
    return ev("freeze", policy=pid, id="D-1", task_class="NON_STATIONARY", regime="normal",
              expected="alpha=+5%", horizon="20 trading days", benchmark="HK.02800")


def outcome(pid="P-17", a="alpha=+1.00%") -> dict:
    return ev("outcome", policy=pid, decision="D-1", actual=a, source="futu_history_kline",
              source_id="kline-1", classification="FORECAST_ERROR", basis="recomputed from RAW bars")


def main() -> int:
    PV = "futu_sim_policy@test"

    # --- A: freeze only -> OBSERVATION --------------------------------------------------------
    a = derive([freeze()], PV)
    check(len(a) == 1 and a[0].learning_level == "OBSERVATION",
          f"A: level={a[0].learning_level if a else None} (expected OBSERVATION)")
    check(a[0].cohort_n == 0, f"A: cohort_n={a[0].cohort_n}")

    # --- B (TEETH): one outcome -> PATTERN, never POLICY_EVIDENCE -------------------------------
    b = derive([freeze(), outcome(a="alpha=-2.00%")], PV)
    check(b[0].learning_level == "PATTERN",
          f"B: level={b[0].learning_level} — a single outcome must be PATTERN")
    check(b[0].learning_level != "POLICY_EVIDENCE", "B: one outcome reached POLICY_EVIDENCE")

    # --- C: three outcomes with both signs -> POLICY_EVIDENCE -----------------------------------
    c = derive([freeze(), outcome(a="alpha=+2.00%"), outcome(a="alpha=-1.00%"),
                outcome(a="alpha=+0.50%")], PV)
    check(c[0].learning_level == "POLICY_EVIDENCE", f"C: level={c[0].learning_level}")
    check(c[0].cohort_n == 3, f"C: cohort_n={c[0].cohort_n}")
    check(c[0].win_loss_mix is True, "C: win_loss_mix not detected")

    # --- D: three same-sign outcomes -> NOT POLICY_EVIDENCE (no losing arm) ---------------------
    d = derive([freeze(), outcome(a="alpha=+1.00%"), outcome(a="alpha=+2.00%"),
                outcome(a="alpha=+3.00%")], PV)
    check(d[0].learning_level == "PATTERN",
          f"D: level={d[0].learning_level} — a one-way cohort is not evidence of skill")

    # --- E: a promotion claim without out-of-sample is refused, not mirrored as PROMOTED --------
    e = derive([freeze(), outcome(a="alpha=+2.00%"), outcome(a="alpha=-1.00%"),
                outcome(a="alpha=+0.50%"),
                ev("promote", policy="P-17", changed="position_size 5->6",
                   review_date="2026-12-31")], PV)
    check(e[0].promotion_state == "CANDIDATE",
          f"E: promotion_state={e[0].promotion_state} (claim without OOS must not become PROMOTED)")
    check(str(e[0].validation_result).startswith("REFUSED:"),
          f"E: refusal not recorded: {e[0].validation_result[:60]}")
    check("out-of-sample" in str(e[0].validation_result),
          f"E: refusal did not name the missing arm: {e[0].validation_result[:80]}")

    # --- F: a demote is mirrored with its review date -------------------------------------------
    f = derive([freeze(), ev("demote", policy="P-17", reason="regime changed",
                             review_date="2026-11-30")], PV)
    check(f[0].promotion_state == "DEMOTED", f"F: promotion_state={f[0].promotion_state}")
    check(f[0].review_date == "2026-11-30", f"F: review_date={f[0].review_date}")

    # --- idempotent sync ------------------------------------------------------------------------
    tmp = Path(tempfile.mkdtemp(prefix="gs_arch_learning_"))
    gs_events = tmp / "events.jsonl"
    gs_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in
                                   [freeze(), outcome(a="alpha=+2.00%"), outcome(a="alpha=-1.00%"),
                                    outcome(a="alpha=+0.50%")]) + "\n", encoding="utf-8")
    arch = ArchStore(tmp / "arch")
    r1 = sync_policy_layer(arch, gs_events, PV)
    r2 = sync_policy_layer(arch, gs_events, PV)
    check(r1["added"] == 1, f"sync added {r1['added']} (expected 1)")
    check(r2["added"] == 0, f"second sync added {r2['added']} (must be idempotent)")
    check(arch.verify_chain() == [], f"chain problems: {arch.verify_chain()}")

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for x in FAILS:
            print("  -", x)
        return 1
    print("gs-arch-learning: OK — OBSERVATION -> PATTERN -> POLICY_EVIDENCE derived with clamp-down; "
          "one-way cohort stays PATTERN; unbacked promotion refused and mirrored as CANDIDATE; "
          "demote mirrored; sync idempotent; chain clean.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
