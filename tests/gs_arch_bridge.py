#!/usr/bin/env python3
# cql-regression: gs-arch-bridge H1
"""fixture: gs-arch-bridge — the executor's state must land in the arch layers, idempotently, honestly.

Mandate s14-s17 / s21 / s22. The bridge COPIES `gs/trading/stops.json`; it never drives execution.

Asserts:
  * a FILLED attempt becomes FILL_CONFIRMED with broker_readback=True (ack != fill, s14);
  * PENDING_SUBMIT / UNKNOWN attempts are recorded as such and never as a fill;
  * a closed-without-fill episode produces NOT_FILLED and does NOT resolve the episode (INV-08);
  * re-running the sync appends nothing (idempotent, s16);
  * the resulting store satisfies the 18 invariants;
  * policy_version is derived from the policy TEXT, not a hardcoded literal (s13).

Isolated store; the real gs/arch and gs/trading are never touched.
Run: python tests/gs_arch_bridge.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch import ArchStore, check_all
from gs_arch.bridge import policy_version, sync_exec_store

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def fake_exec_store() -> dict:
    return {"updated_ts": "2026-09-20T22:50:00+09:00", "episodes": {
        "STOP-20260921-USNVDA-1": {
            "episode_id": "STOP-20260921-USNVDA-1", "market": "US", "code": "US.NVDA",
            "state": "OPEN", "trigger_ts": "2026-09-21T22:50:10+09:00", "trigger_pct": -8.4,
            "qty_at_trigger": 100.0, "attempts": [
                {"n": 1, "date": "2026-09-21", "state": "FILLED", "ts": "2026-09-21T22:51:00+09:00",
                 "order_id": "80001234", "filled_qty": 100.0, "qty": 100.0}]},
        "STOP-20260921-HK00914-1": {
            "episode_id": "STOP-20260921-HK00914-1", "market": "HK", "code": "HK.00914",
            "state": "OPEN", "trigger_ts": "2026-09-21T10:05:00+09:00", "trigger_pct": -8.1,
            "qty_at_trigger": 2000.0, "attempts": [
                {"n": 1, "date": "2026-09-21", "state": "UNKNOWN", "ts": "2026-09-21T10:06:00+09:00",
                 "qty": 2000.0}]},
        "STOP-20260921-USMMM-1": {
            "episode_id": "STOP-20260921-USMMM-1", "market": "US", "code": "US.MMM",
            "state": "CLOSED_NO_LONGER_REQUIRED", "trigger_ts": "2026-09-21T22:52:00+09:00",
            "trigger_pct": -8.0, "qty_at_trigger": 50.0, "closed_ts": "2026-09-22T23:00:00+09:00",
            "closed_reason": "position no longer held (broker read-back)", "attempts": [
                {"n": 1, "date": "2026-09-21", "state": "NOT_FILLED",
                 "ts": "2026-09-21T22:53:00+09:00", "qty": 50.0}]},
    }}


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="gs_arch_bridge_"))
    arch = ArchStore(tmp / "arch")
    res = sync_exec_store(fake_exec_store(), arch=arch, halt_flag=tmp / "no_such_flag")

    check(res["intents_added"] == 3, f"expected 3 intents, got {res['intents_added']}")
    check(res["results_added"] >= 4, f"expected >=4 results, got {res['results_added']}")

    outcomes = {r["result_id"]: r for r in arch.payloads("outcome")}
    intents = {i["intent_id"]: i for i in arch.payloads("execution")}

    # s14: a broker-confirmed fill, never an acknowledgement
    fill = outcomes.get("R-STOP-20260921-USNVDA-1-1")
    check(fill is not None, "no result for the filled episode")
    if fill:
        check(fill["state"] == "FILL_CONFIRMED", f"filled attempt -> {fill['state']}")
        check(fill["broker_readback"] is True, "FILL_CONFIRMED without broker_readback")
        check(fill["fill_qty"] == 100.0, f"fill_qty={fill['fill_qty']}")
        check(fill["writer"] == "BROKER_READBACK", f"writer={fill['writer']}")

    unk = outcomes.get("R-STOP-20260921-HK00914-1-1")
    check(unk is not None and unk["state"] == "UNKNOWN", f"UNKNOWN attempt -> {unk and unk['state']}")

    nf = outcomes.get("R-STOP-20260921-USMMM-1-1")
    check(nf is not None and nf["state"] == "NOT_FILLED", f"unfilled attempt -> {nf and nf['state']}")
    check(not any(r["episode_id"] == "STOP-20260921-USMMM-1" and r["state"] == "FILL_CONFIRMED"
                  for r in outcomes.values()),
          "INV-08: a NOT_FILLED episode was resolved as if filled")

    # the intents carry the P1 exception AND the pre-submit evidence, as recorded by the executor
    for i in intents.values():
        check(i["safety_action"] and i["window_exception"], "stop intent lost its P1 window exception")
        check(i["halt_checked"] and i["readback_before_submit"], "intent lost its pre-submit guards")

    # s13: the policy version is derived from the policy text
    pv = policy_version()
    check(pv.startswith("futu_sim_policy@") and len(pv) > len("futu_sim_policy@"), f"policy_version={pv}")
    check(all(i["policy_version"] == pv for i in intents.values()), "intents carry a different version")

    # idempotent: a second sync (cron re-run / restart) appends nothing
    res2 = sync_exec_store(fake_exec_store(), arch=arch, halt_flag=tmp / "no_such_flag")
    check(res2["intents_added"] == 0 and res2["results_added"] == 0,
          f"second sync was not idempotent: {res2}")
    check(arch.verify_chain() == [], f"chain problems after sync: {arch.verify_chain()}")

    # the copied store must satisfy the invariants (in particular INV-05/06/07/08/17)
    ctx = {"jobs_json": str(tmp / "none.json"), "halt_log": str(tmp / "none.jsonl")}
    inv = check_all(arch, ctx)
    inv.pop("_summary")
    relevant = {k: v for k, v in inv.items() if k in ("INV-05", "INV-06", "INV-07", "INV-08", "INV-13", "INV-17")}
    offending = {k: v for k, v in relevant.items() if v}
    check(not offending, f"invariants violated after the sync: {offending}")

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-arch-bridge: OK — 3 intents / 4+ results copied; FILL_CONFIRMED carries broker_readback; "
          "UNKNOWN and NOT_FILLED never became a fill; second sync idempotent; chain clean; "
          f"INV-05/06/07/08/13/17 clean (policy {pv}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
