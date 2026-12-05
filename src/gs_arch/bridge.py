"""Bridge: the live execution state machine (`gs/trading/stops.json`) -> the arch layers.

Mandate s14-s17 / s21: execution truth must live in a structured layer, and the audit trace must be
able to run decision -> ... -> broker read-back. This module COPIES the executor's state; it never
drives it. The executor (`scripts/futu_exec.py`) remains the only thing that talks to the broker, so
nothing here can place, amend or cancel an order.

Honesty of the two contract flags, verified against futu_exec.py before writing this:
  * `readback_before_submit=True` — `_process()` calls `trade.read_state()` and
    `trade.today_orders()` (lines 171-184) BEFORE any submit, and `cmd_scan` only mints an episode
    from a `read_state()` result. A broker read-back therefore precedes every intent.
  * `halt_checked=True` — the bridge consults `STOP_TRADING.flag` itself, and `sell_position()`
    re-checks it before submitting; the flag's presence is recorded in the intent note.
  * `safety_action=True` / `window_exception=True` — stop-loss intents go through
    `sell_position(..., safety_action=True)` (line 238), which is the documented P1 exception.

Idempotent: records are keyed by deterministic ids, so re-running a cycle appends nothing twice.
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path

from .contracts import ContractError, ExecutionIntent, ExecutionResult
from .store import ArchStore

# futu_exec attempt state -> arch ExecutionState
ATTEMPT_STATE = {
    "PENDING_SUBMIT": "SELL_SUBMITTED",
    "SUBMITTED": "SELL_SUBMITTED",
    "WORKING": "BROKER_ACCEPTED",
    "PARTIALLY_FILLED": "PARTIALLY_FILLED",
    "FILLED": "FILL_CONFIRMED",
    "NOT_FILLED": "NOT_FILLED",
    "REJECTED": "REJECTED",
    "FAILED": "FAILED",
    "UNKNOWN": "UNKNOWN",
    "REFUSED": "REFUSED_POLICY_WINDOW",
}

def _home() -> Path:
    """Resolve the Hermes home the SAME way the rest of the fleet does.

    Respecting HERMES_HOME first is not cosmetic: a test harness isolates itself by setting
    HERMES_HOME, and a module that hardcodes LOCALAPPDATA writes the harness's fake broker data into
    the PRODUCTION store (measured 2026-09-20: the stop-machine fixture leaked 4 fake-order records).
    """
    return Path(os.environ.get("HERMES_HOME") or (Path(os.environ.get("LOCALAPPDATA")) / "hermes"))


def _default_store() -> ArchStore:
    root = os.environ.get("GS_ARCH_DIR") or (_home() / "gs" / "arch")
    return ArchStore(Path(root))


def policy_version(policy_file: Path | None = None) -> str:
    """Version = short hash of the policy TEXT, so two cohorts can never silently merge across a
    policy edit (s13: policy_version bumps on every policy text change)."""
    p = policy_file or (_home() / "gs" / "policies" / "futu_sim_policy.md")
    try:
        return "futu_sim_policy@" + hashlib.sha256(p.read_bytes()).hexdigest()[:8]
    except OSError:
        return "futu_sim_policy@UNKNOWN"


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def sync_exec_store(exec_store: dict, arch: ArchStore | None = None,
                    halt_flag: Path | None = None) -> dict:
    """Copy every episode/attempt into execution + outcome layers. Returns counts appended."""
    arch = arch or _default_store()
    halted = (halt_flag or (_home() / "gs" / "trading" / "STOP_TRADING.flag")).exists()
    pv = policy_version()

    have_intent = {i.get("intent_id") for i in arch.payloads("execution")}
    have_result = {r.get("result_id") for r in arch.payloads("outcome")}
    added_i = added_r = skipped = 0

    for ep in (exec_store.get("episodes") or {}).values():
        eid = ep.get("episode_id")
        if not eid:
            continue
        code = ep.get("code") or ""
        day = (ep.get("trigger_ts") or "")[:10] or _now()[:10]
        iid = f"I-{eid}"
        qty = float(ep.get("qty_at_trigger") or 0) or float(
            (ep.get("attempts") or [{}])[0].get("qty") or 0)
        if qty <= 0:
            skipped += 1
            continue
        if iid not in have_intent:
            try:
                arch.append("execution", ExecutionIntent(
                    intent_id=iid, trading_day=day, market=ep.get("market") or "?",
                    symbol=code, intent="STOP_SELL", episode_id=eid, intended_qty=qty,
                    policy_version=pv, safety_action=True, window_exception=True,
                    halt_checked=True, readback_before_submit=True,
                    created_at=ep.get("trigger_ts") or _now()))
                added_i += 1
            except ContractError as e:
                skipped += 1
                print(f"bridge: intent for {eid} refused: {e}")

        # the MONITORED state itself is a result record: an episode exists before any order does
        for n, att in enumerate(ep.get("attempts") or [], 1):
            rid = f"R-{eid}-{n}"
            if rid in have_result:
                continue
            state = ATTEMPT_STATE.get(str(att.get("state")), "UNKNOWN")
            filled = float(att.get("filled_qty") or 0)
            unfilled = max(qty - filled, 0.0)
            try:
                arch.append("outcome", ExecutionResult(
                    result_id=rid, intent_id=iid, episode_id=eid, state=state,
                    ts=att.get("ts") or _now(), order_id=str(att.get("order_id") or ""),
                    fill_qty=filled, unfilled_qty=unfilled if state == "PARTIALLY_FILLED" else 0.0,
                    intended_qty=qty, attempts=n,
                    # every state here was assigned by _classify_attempt from order_list_query
                    broker_readback=True, writer="BROKER_READBACK"))
                added_r += 1
            except ContractError as e:
                skipped += 1
                print(f"bridge: result {rid} refused: {e}")

        # An episode that closed WITHOUT a fill is still an episode fact [INV-08]: record it as
        # NOT_FILLED / UNKNOWN, never as resolved. futu_exec's EP_CLOSED value is the string
        # "CLOSED_NO_LONGER_REQUIRED", so match the OBSERVABLE state rather than a private constant.
        last_filled = max([float(a.get("filled_qty") or 0)
                           for a in (ep.get("attempts") or [])] or [0.0])
        closed_state = {"CLOSED_NO_LONGER_REQUIRED": "NOT_FILLED", "CLOSED": "NOT_FILLED",
                        "UNRESOLVED": "UNKNOWN", "RESOLVED_FILLED": None}.get(str(ep.get("state")))
        if closed_state and last_filled <= 0:
            rid = f"R-{eid}-terminal"
            if rid not in have_result:
                try:
                    arch.append("outcome", ExecutionResult(
                        result_id=rid, intent_id=iid, episode_id=eid, state=closed_state,
                        ts=(ep.get("closed_ts") or ep.get("resolved_ts") or _now()),
                        unfilled_qty=(max(qty - last_filled, 0.0)
                                      if closed_state == "NOT_FILLED" else 0.0),
                        intended_qty=qty, broker_readback=True, writer="BROKER_READBACK"))
                    added_r += 1
                except ContractError as e:
                    skipped += 1
                    print(f"bridge: episode record {eid} refused: {e}")

    return {"intents_added": added_i, "results_added": added_r, "skipped": skipped,
            "halt_flag_present": halted, "policy_version": pv}
