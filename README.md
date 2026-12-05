# Agent General Staff

An institutional architecture for AI agents that must make decisions they can be held to.

Most agent frameworks optimise for *doing more*. This one optimises for **being checkable**: every
mission has an intent, an end-state, an owner and a verifier; every state change is an append to a
hash-chained log; every claim of "done" needs a verification that recomputes from raw input; and the
enforcement code **refuses**, it does not warn.

The design assumption is that an agent that can silently mark its own work complete is worse than an
agent that cannot work at all. So the interesting part of this repo is not the task loop — it is the
set of refusals.

---

## Core ideas

**1. An append-only, hash-chained event log is the only source of truth.**
`store/events.jsonl` (created by `gs.py init`) — each record carries `prev` and `hash`. Mission state is derived from the log,
never stored beside it. History is corrected by appending, never by editing.

**2. Illegal transitions are refused by code.**
`COMPLETED` cannot happen without a PASS verification that recomputed the values. The engine has no
"force" path, because a guard that can be bypassed is not a guard.

**3. Verification must recompute from RAW input.**
`verify --raw-inputs a.pdf --recomputed pages=16`. A verifier that only read someone else's summary is
downgraded to a *review*, not counted as independent verification.

**4. Objections are typed, and unanswered ones block completion.**
`MISSING_EVIDENCE`, `UNDEFINED_END_STATE`, `FALSE_COMPLETENESS`, … Every objection must be answered; a
material objection left open keeps the mission out of `COMPLETED`.

**5. ACCEPT requires a measurable change.**
Cost, risk, dependencies, tier or evidence refs must move. Re-wording is not a change. This is the
difference between a review process and a theatre process.

**6. All-reject plus one evidence-backed objection is itself a finding.**
`DEBATE_THEATRE_SUSPECTED` — the engine treats unanimous stonewalling as a signal, not as rigour.

**7. A red team cannot argue its own verdict.**
Checks are executed, hashed and recorded; the verdict (`UNTESTED` / `WEAKENED` / `DEBUNKED` /
`CONFIRMED`) is computed in code. Independence is counted per *source class*, not per check, so three
readings of one file are one source.

**8. A result is not a lesson.**
Repeated fingerprints become *eligible for investigation* — they do not become rules. Policy promotion
needs a cohort (n≥3), a mixed win/loss record, out-of-sample evidence and a measurable change.
**"NO LEARNING" is a legal output.**

**9. Role authority is separate from the roster.**
Who *may* write a layer is defined by contract, not by which agent happens to be running. Removing an
agent names the unmanned layer instead of failing silently; a contract fingerprint proves that swapping
agents does not move a contract.

---

## Repository layout

```
src/gs.py              mission/objection/verification engine (single entry point, zero deps)
src/gs_arch/           layered architecture: contracts, invariants, audit, cohort, learning, red team
src/gs_arch_cli.py     operator surface (read-mostly, zero LLM)
src/gs_selftest.py     43 expectations, both directions of every rule
src/gs_canary0*.py     detection + deliberation canaries
src/gs_scheduler_guard.py   INV-16 + stuck/duplicate detection, silent when healthy
tests/                 regression fixtures; each one is proven to fail when its guard is removed
docs/                  institution spec + design reviews (v1.1 → v1.4, Chinese)
docs/SUMMARY_EN.md     English summary of those design reviews
store/templates/       mission order, objection, AAR, verification table
```

Read `docs/SUMMARY_EN.md` for the design in English: the five acceptance failures, the autonomy grid,
tiers T1–T4, the objection lifecycle, and the verification ladder.

## Quick start

```bash
python src/gs.py init              # creates the store (event log) on first run
python src/gs_selftest.py          # 43 expectations; exit 0 means the teeth are intact
python tests/run_all.py            # regression fixtures (see Verification below)
python src/gs.py status
python src/gs.py new --id M-001 --intent "..." --objective "..." --end-state "..." \
    --tier T2 --authority R1 --success "..." --evidence "..." --schwerpunkt "..."
python src/gs.py verify --mission M-001 --result PASS --raw-inputs report.pdf --recomputed pages=16
```

## Verification (measured, not asserted)

On a clean clone of this repo:

| Check | Result |
|---|---|
| `src/gs_selftest.py` | **43/43** expectations met |
| `src/gs_arch_cli.py invariants` | **18/18** invariants hold, 0 violations |
| `tests/run_all.py` | **17 passed, 0 failed, 0 skipped** |

`tests/fakes/futu_gs_executor.py` is a **reference shim**, clearly not the deployed executor: it
implements only the documented execution gate (same-day, per-book, authorised TRADE only; no averaging
up; exposure headroom binds) so the safety fixture can exercise those rules without publishing broker
code. Swap in your own executor and keep the same `executable` / `plan` / `book_equity` surface — the
fixture keeps its teeth.

Everything is stdlib Python. No API keys, no services, no model calls — the institution is the code
path, not a prompt.

## What is deliberately NOT in this repo

This is the generic governance core. The deployment it came from also drove a brokerage integration
(order paths, position policy, drawdown halts); that application layer, its data, and all account
material are excluded. What remains is the part that is reusable by any agent system that needs to be
audited rather than trusted.

The code still contains hooks that application layer used (an execution bridge, an order budget, a
position-exit gate). They are generic in shape and carry no credentials, accounts or positions — but a
reader will see the seams, and that is deliberate: pretending the core was invented without an
application would be a less honest repo.

## Honest status

- The canaries are **self-administered**: the same model plays every seat. They demonstrate the
  *mechanism* (protocol + discrimination), never independent cognition. The correct phrasing is
  "deliberation mechanism demonstrated", not "staff institution proven".
- The capability matrix records what was actually demonstrated, with the demonstration named. An
  empty cell means "not shown", not "assumed".

## Wiring it into your own agent

1. **Make the store the only truth.** Your task runner writes through `gs.py new` / `order` / `state`.
   Nothing else may record state — otherwise the hash chain proves a history nobody used.
2. **Separate the verifier from the executor.** Run verification in a different process with
   `--raw-inputs`, and have it recompute the values. A verifier that reads the executor's own summary is
   a review, and the engine labels it that way.
3. **File objections from review, not from the executor.** An open material objection blocks
   `COMPLETED` — that is the mechanism that stops "done" from being self-declared.
4. **Gate externally-effective actions by tier.** T3 notifies, T4 needs an approval record; the state
   machine refuses a T4 mission without one.
5. **Record outcomes with a source id**, and promote policy only with a cohort — `NO LEARNING` is a
   valid result and should be a normal output, not a failure.
6. **Replace the shim, not the gate.** Point `executable()` at your real executor and keep the
   refusals; the fixture in `tests/` is what tells you the refusals still work.

```python
# a minimal mission lifecycle
gs("new", "--id", "M-101", "--intent", "ship the report", "--objective", "verified artifact",
   "--end-state", "report exists and reconciles", "--tier", "T2", "--authority", "R1",
   "--success", "8/8 fields", "--evidence", "reports/r.md", "--schwerpunkt", "reconciliation")
gs("order", "--id", "M-101", "--purpose", "write and verify", "--verification", "recompute from RAW",
   "--executor", "worker-1")
gs("state", "--id", "M-101", "--to", "ACTIVE")
gs("verify", "--mission", "M-101", "--result", "PASS", "--raw-inputs", "report.pdf", "--recomputed", "pages=16")
gs("state", "--id", "M-101", "--to", "COMPLETED")
```

## License

MIT — see `LICENSE`.
