#!/usr/bin/env python
"""gs_ir_request.py -- GS side of the request-driven ID channel (ZERO LLM).

Design: reports/ID_GS_REQUEST_CHANNEL_DESIGN_2026-09-20.md (v2).
Commander decisions 2026-09-20: the LLM lock does not apply to GS, so a request IS the trigger
(no per-request authorization); **GS is not cost/frequency limited — the coming week is an
OBSERVATION PERIOD** (so caps are measured and reported, never enforced); ID may cite internal/WM
data provided it is sanitised.

One open request at a time; every transition is appended to a hash-chained ledger.

Commands
  submit --codes A,B --questions "..." [--reason TEXT] [--deadline ISO] [--max-cost USD]
  list                       open + recent requests
  status [--json]            observation-mode banner, ledger chain, next deadline
  expire                     mark past-deadline SUBMITTED requests EXPIRED (terminal)
  serve --request-id ID --brief PATH [--cost USD] [--note TEXT]     (ID side, on completion)
  fail  --request-id ID --reason TEXT                              (ID side, on failure)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):      # importing under a redirected stdout must not crash
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
def _gs_store() -> Path:
    """Resolve the GS store from THIS file's location, the way gs.py does.

    Measured failure (2026-09-21): keying off HERMES_HOME broke the channel. A profile cron runs
    with HERMES_HOME=<root>/profiles/<name>, so TRADING pointed at a directory that does not
    exist; the watcher therefore printed IR-WATCH IDLE forever and the hash gate suppressed the
    agent on every tick (35 suppressions in one day, zero briefs ever produced).
    GS_DIR is an explicit override and always wins (same env var gs.py uses); without it the store
    is resolved from THIS file's location, then HERMES_HOME only as a last resort. When GS_DIR
    lacks a ledger while the script-location store has one, that divergence is printed loudly --
    a profile-scoped GS_DIR would otherwise let ID write into a store GS never reads (accepted
    residual risk: an explicit override is the operator's call, but it must never be silent).
    """
    script_store = Path(__file__).resolve().parent.parent / "gs"
    gs_dir = Path(os.environ["GS_DIR"]) if os.environ.get("GS_DIR") else None
    if gs_dir is not None:
        if not (gs_dir / "trading" / "ir_requests.jsonl").exists() and \
                (script_store / "trading" / "ir_requests.jsonl").exists():
            print(f"gs_ir_request: WARNING GS_DIR={gs_dir} holds no ledger while {script_store} "
                  f"does -- writing where GS will not look unless that is deliberate",
                  file=sys.stderr)
        return gs_dir
    if script_store.is_dir():
        return script_store
    home = os.environ.get("HERMES_HOME")
    return (Path(home) / "gs") if home else script_store


TRADING = _gs_store() / "trading"
LEDGER = TRADING / "ir_requests.jsonl"
BRIEFS = TRADING
JST = timezone(timedelta(hours=9))
DEFAULT_TTL_H = 24
MAX_CODES_PER_MARKET = 5
OBSERVATION_UNTIL = "2026-09-28"        # Commander: no caps this week -- observe, measure, then decide
CAPS_ENFORCED = False                   # set True only on a later Commander decision
CAP_DEFAULT = 5.0                       # USD per request; consulted only when CAPS_ENFORCED
                                        # (was referenced without being defined -> NameError the
                                        # day caps get switched on)

# F1 (Commander 2026-09-21): the ANSWER FORMAT travels WITH the request. Measured failure that
# forced it: futu_coa_pack.py credits a code only when its section carries `evidence_sufficient:
# yes`, but that requirement lived only in the coa_pack parser and in the GS-side job prompt --
# the ID job prompt never mentioned it, so a 47 KB cited brief scored `answered=none` and GS would
# have read "zero layer-2 evidence" while holding the evidence. One writer, one reader, one
# contract: it lives here, in the record the answering seat actually reads.
ANSWER_FORMAT = (
    "每個代號獨立一段；段標題必須用 canonical 代號（例：`## HK.00688 中國海外發展`、"
    "`## US.DB 德意志銀行`），唔准只寫公司名或交易所別名；每段內必須有一行 "
    "`evidence_sufficient: yes` 或 `evidence_sufficient: no`；每條結論附來源（URL 或報告名）＋"
    "日期；查唔到寫 UNKNOWN，唔准估算。下游 futu_coa_pack.py 只承認有 `evidence_sufficient: yes` "
    "嘅代號段 -- 標記缺失＝該代號當零證據。"
)

OPEN_STATES = ("SUBMITTED", "IN_PROGRESS")
TERMINAL = ("SERVED", "FAILED", "REFUSED", "EXPIRED")


def now() -> datetime:
    return datetime.now(JST)


def stamp() -> str:
    return now().isoformat(timespec="seconds")


def die(msg: str, code: int = 2):
    print(f"REFUSED: {msg}")
    raise SystemExit(code)


def append(rec: dict) -> dict:
    """Same hash-chain recipe as gs.py/trades.jsonl: prev + sha256[:16] over the body."""
    TRADING.mkdir(parents=True, exist_ok=True)
    prev = "GENESIS"
    if LEDGER.exists():
        lines = [ln for ln in LEDGER.read_text(encoding="utf-8", errors="replace").splitlines()
                 if ln.strip()]
        # Walk back to the last line that is a JSON object carrying a hash: a torn tail must not
        # make every future submit/serve/fail traceback, which would end the channel for good.
        for ln in reversed(lines):
            try:
                row = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row.get("hash"):
                prev = row["hash"]
                break
    body = {**rec, "ts": stamp(), "prev": prev}
    blob = json.dumps(body, ensure_ascii=False, sort_keys=True)
    body["hash"] = hashlib.sha256((prev + blob).encode("utf-8")).hexdigest()[:16]
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=False) + "\n")
    return body


def events() -> list[dict]:
    """Parsed ledger records. One damaged line must never take the channel down.

    A torn append can leave a half-written multi-byte character (the file is written with
    ensure_ascii=False), so decode with errors="replace" instead of raising, and drop anything
    that is not a JSON object -- a bare `42` or `[]` line would otherwise crash every caller
    with AttributeError and the agent could never run again without hand-editing the ledger.
    """
    if not LEDGER.exists():
        return []
    try:
        text = LEDGER.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for ln in text.splitlines():
        if not ln.strip():
            continue
        try:
            obj = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def state_of(rid: str) -> tuple[str, dict]:
    """Latest transition wins. Nothing is ever rewritten -- the ledger is append-only."""
    latest = {}
    for e in events():
        if e.get("request_id") == rid:
            latest = e
    return (latest.get("state") or "UNKNOWN"), latest


def all_requests() -> dict[str, dict]:
    """Identity fields come from the FIRST record, state/artefacts from the LATEST.

    Folding BOTH is required: a terminal transition (SERVED/FAILED/EXPIRED) carries no codes or
    digest, so reading only the latest record would make `asked_recently` blind and let an identical
    ask be repeated -- exactly the hole the cooldown exists to close.
    """
    first: dict[str, dict] = {}
    latest: dict[str, dict] = {}
    for e in events():
        rid = e.get("request_id")
        if not rid:
            continue
        first.setdefault(rid, e)
        latest[rid] = e
    return {rid: {**e0, **latest[rid], "state": latest[rid].get("state", "UNKNOWN"),
                  # keep the ORIGINAL submission time: folding to the latest ts made a request
                  # that was touched once after days of silence look freshly opened, so the
                  # unserved watchdog could never cross its threshold (found in review 2026-09-21)
                  "opened_ts": e0.get("ts")}
            for rid, e0 in first.items()}


def _parse_dt(value) -> datetime | None:
    """ISO-8601 -> aware datetime in JST. Naive input is read as JST, never a TypeError."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=JST)


def expired(rec: dict) -> bool:
    dt = _parse_dt(rec.get("deadline"))
    # An unreadable deadline is NOT expired: treating it as expired would silently drop a live
    # request, and the old compare raised TypeError on a naive date, killing every caller.
    return dt is not None and now() > dt


def open_requests() -> dict[str, dict]:
    """Actionable = SUBMITTED/IN_PROGRESS and not past its deadline."""
    return {rid: r for rid, r in all_requests().items()
            if r["state"] in OPEN_STATES and not expired(r)}


def request_digest(codes: list[str], questions: str) -> str:
    """Content digest of an ask -- lets an emitter skip repeating an identical question."""
    blob = "|".join(sorted(codes)) + "||" + (questions or "")
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def asked_recently(digest: str, days: int = 3) -> dict | None:
    """The most recent request with this digest inside the window, or None."""
    cutoff = (now() - timedelta(days=days)).isoformat(timespec="seconds")
    hit = None
    for rid, r in sorted(all_requests().items()):
        if r.get("digest") == digest and (r.get("ts") or "") >= cutoff:
            hit = {"request_id": rid, **r}
    return hit


def cmd_submit(a) -> int:
    codes = [c.strip() for c in (a.codes or "").replace(";", ",").split(",") if c.strip()]
    if not codes:
        die("--codes is required (a request must name what it is about)")
    per_market = {}
    for c in codes:
        per_market[c.split(".")[0]] = per_market.get(c.split(".")[0], 0) + 1
    over = {m: n for m, n in per_market.items() if n > MAX_CODES_PER_MARKET}
    if over:
        die(f"too many codes for {over} (max {MAX_CODES_PER_MARKET} per market) -- a request is a "
            f"NARROW ask, not 'research the market'")
    if not (a.questions or "").strip():
        die("--questions is required: a request without a question is not answerable")
    if len(a.questions) > 500:
        die("--questions too long (max 500 chars) -- bound the ask")
    cur_open = open_requests()
    if cur_open:
        die(f"one request is already open ({', '.join(cur_open)}) -- finish or expire it first "
            f"(never silently queued)")
    if a.max_cost and CAPS_ENFORCED and float(a.max_cost) > CAP_DEFAULT:
        die(f"--max-cost {a.max_cost} exceeds the enforced cap {CAP_DEFAULT}")
    deadline = a.deadline or (now() + timedelta(hours=DEFAULT_TTL_H)).isoformat(timespec="seconds")
    rid = f"IR-{now():%Y%m%d-%H%M%S}"
    existing = all_requests()
    if rid in existing:                    # a same-second re-submit must not collide with the first
        n = 2
        while f"{rid}-{n}" in existing:
            n += 1
        rid = f"{rid}-{n}"
    append({"kind": "ir_request", "request_id": rid, "state": "SUBMITTED", "requester": "GS",
            "codes": codes, "questions": a.questions.strip(), "reason": a.reason,
            "answer_format": ANSWER_FORMAT,
            "digest": request_digest(codes, a.questions.strip()),
            "deadline": deadline, "max_cost_usd": float(a.max_cost) if a.max_cost else None,
            "caps_enforced": CAPS_ENFORCED, "observation_until": OBSERVATION_UNTIL,
            "policy_version": a.policy_version})
    print(f"submitted {rid}: {len(codes)} code(s), deadline {deadline}")
    print("  caps are NOT enforced (Commander 2026-09-20: observation period until "
          f"{OBSERVATION_UNTIL}) -- spend is MEASURED and reported instead")
    print(f"  ledger: {LEDGER}")
    return 0


def cmd_list(a) -> int:
    reqs = all_requests()
    if not reqs:
        print("no requests recorded")
        return 0
    for rid in sorted(reqs):
        r = reqs[rid]
        flag = "OPEN" if rid in open_requests() else r["state"]
        print(f"  {rid}  {flag:12} codes={len(r.get('codes') or [])} "
              f"deadline={r.get('deadline')} brief={r.get('brief') or '-'}")
    return 0


def cmd_status(a) -> int:
    op = open_requests()
    info = {"observation_mode": not CAPS_ENFORCED, "observation_until": OBSERVATION_UNTIL,
            "max_cost_usd_default": None, "open": list(op), "ledger": str(LEDGER),
            "ledger_events": len(events())}
    if a.json:
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return 0
    print(f"observation mode: {not CAPS_ENFORCED} (until {OBSERVATION_UNTIL}) -- caps measured, "
          f"never enforced")
    print(f"open requests: {len(op)}" + (f" -> {', '.join(op)}" if op else ""))
    print(f"ledger: {LEDGER} ({len(events())} events)")
    return 0


def cmd_expire(a) -> int:
    n = 0
    for rid, r in all_requests().items():
        if r["state"] in OPEN_STATES and expired(r):
            append({"kind": "ir_request", "request_id": rid, "state": "EXPIRED",
                    "reason": f"deadline {r.get('deadline')} passed unserved"})
            n += 1
            print(f"EXPIRED {rid}")
    print(f"expired: {n}")
    return 0


def _finish(a, state: str, **extra) -> int:
    cur, rec = state_of(a.request_id)
    if cur not in OPEN_STATES:
        die(f"{a.request_id} is {cur}, not open -- refusing to mark it {state}")
    append({"kind": "ir_request", "request_id": a.request_id, "state": state, **extra})
    print(f"{a.request_id} -> {state}")
    return 0


def cmd_serve(a) -> int:
    brief = Path(a.brief)
    if brief.is_dir():
        # `--brief gs/trading/..` used to pass the containment test and then blow up in read_text
        die(f"brief {brief} is a directory, not a file")
    if not brief.is_file():
        die(f"brief {brief} does not exist -- a receipt without an artefact is not a service")
    # realpath on BOTH sides, and on the brief itself: a string compare breaks when the same
    # directory is spelled two ways on Windows (8.3 short name MAHOWA~1 vs the long name), and a
    # junction/symlinked FILE inside BRIEFS would otherwise pass while its target lives outside.
    real_brief = os.path.realpath(brief)
    real_dir = os.path.realpath(BRIEFS)
    try:
        same = os.path.samefile(os.path.dirname(real_brief), real_dir)
    except OSError:
        same = os.path.dirname(real_brief) == real_dir
    if not same:
        die(f"brief must live in {BRIEFS} (report-only write access)")
    # Sanitisation gate: internal data is allowed, infrastructure leakage is not (Commander 2026-09-20).
    import brief_sanitise            # same tree; imported here so the plain commands stay cheap
    blocks, warns = brief_sanitise.scan(brief.read_text(encoding="utf-8", errors="replace"))
    if blocks:
        die(f"brief failed the sanitisation gate ({len(blocks)} blocking pattern(s); first: line "
            f"{blocks[0]['line']} {blocks[0]['label']}) -- fix the brief, never serve it")
    for w in warns:
        print(f"  note: internal id at line {w['line']} ({w['label']}) -- redact if this brief "
              f"ever leaves the fleet")
    return _finish(a, "SERVED", brief=str(brief), cost_usd=float(a.cost) if a.cost else None,
                   note=a.note, sanitise_warnings=len(warns))


def cmd_fail(a) -> int:
    return _finish(a, "FAILED", reason=a.reason)


def main() -> int:
    ap = argparse.ArgumentParser(prog="gs_ir_request.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("submit")
    p.add_argument("--codes", required=True); p.add_argument("--questions", required=True)
    p.add_argument("--reason"); p.add_argument("--deadline"); p.add_argument("--max-cost")
    p.add_argument("--policy-version"); p.set_defaults(fn=cmd_submit)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    p = sub.add_parser("status"); p.add_argument("--json", action="store_true"); p.set_defaults(fn=cmd_status)
    sub.add_parser("expire").set_defaults(fn=cmd_expire)
    p = sub.add_parser("serve")
    p.add_argument("--request-id", required=True); p.add_argument("--brief", required=True)
    p.add_argument("--cost"); p.add_argument("--note"); p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("fail")
    p.add_argument("--request-id", required=True); p.add_argument("--reason", required=True)
    p.set_defaults(fn=cmd_fail)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
