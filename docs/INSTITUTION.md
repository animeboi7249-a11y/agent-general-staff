# General Staff institution (GS) — how to operate it


# General Staff institution (GS) — how to operate it

Design docs: `reports/GS_REFORM_v1_1_REVIEW_*.md` (逐節審閱) · `v1_2_SUPPLEMENT` (資訊邊界/IR blind/GS-4)
· `v1_3_DELIBERATION` (objection lifecycle + canary) · `v1_4_DELIBERATION_FIX` (反劇場修正)。

**Enforcement lives in ONE script: `src/gs.py`** (store `store/`). No agents, no resident processes.

## Iron rules (the script refuses, it does not warn)

1. `events.jsonl` is append-only + hash-chained. Never edit it by hand — always via `gs.py`.
2. Illegal state transitions are refused. `COMPLETED` needs a **PASS verify with recomputed values**.
3. A verifier must **recompute from RAW input** (`--raw-inputs` + `--recomputed k=v`); passing
   `--context-exposed true` downgrades the run to "review", not independent verification.
4. Objections are typed and **must be answered**; unanswered material objections block `COMPLETED`.
5. `ACCEPT` requires a **measurable** attribute change (cost / risk / dependencies / tier / evidence_refs).
   Re-wording is not a change. `REJECT_WITH_REASON` is only allowed with reason-type EVIDENCE or AUTHORITY.
6. All-reject + at least one evidence-backed objection => `DEBATE_THEATRE_SUSPECTED`
   (trigger an independent challenger / human sampling — never force an accept).
7. An accepted change that later disappears => `OBJECTION_REVERTED`.
8. Fingerprints auto-count: the 2nd occurrence prints `REPEATED`. **Read this precisely:** count ≥2 means
   a repeated pattern was DETECTED and the case becomes **eligible for investigation** — it is NOT a
   lesson and NOT a rule change. A rule may only change after cohort evidence + out-of-sample + the
   learning gate (Commander correction, 2026-09-19).

## Daily commands

```bash
PY=python
$PY src/gs.py status                 # missions, open objections, fingerprints, capability matrix
$PY src/gs.py check                  # chain integrity + invariant violations (exit 1 on problems)
$PY src/gs.py new --id M-001 --intent ... --objective ... --end-state ... --tier T2 \
      --authority R1 --success '...' --evidence '...' --schwerpunkt '...'
$PY src/gs.py order --id M-001 --purpose ... --verification 'recompute from RAW' --executor me
$PY src/gs.py state --id M-001 --to ACTIVE
$PY src/gs.py objection --mission M-001 --oid O-1 --by GS-4 --type MISSING_EVIDENCE --text ... --evidence f1
$PY src/gs.py respond  --mission M-001 --oid O-1 --by GS-2 --response ACCEPT --changed risk
$PY src/gs.py verify   --mission M-001 --result PASS --raw-inputs a.pdf --recomputed pages=16
$PY src/gs.py aar      --mission M-001 --expected ... --observed ... --lesson ...
$PY src/gs.py fingerprint --fp silent-failure --subsystem X --root-cause-type Y --evidence path
$PY src/gs.py cap --id <cap-id> --task-class <class> --result PASS --spec-defect no --note "what was measured"
```

`cap --result` must be PASS/FAIL and `--spec-defect` yes/no (canonicalised on write). The capability
matrix is the fleet's evidence ledger: record a class only after the ability was demonstrated, and
name the demonstration in `--note` so a later reader can re-check it.

Tier decides authorization: **T1/T2 auto; T3 needs `--approval cos`; T4 needs `--approval commander`.**

## GS-R — the internal red team (verdict computed, never argued)

`gs.py redteam` attacks a GS claim. Modelled on `scripts/intel_dept/int_05_red_team.py` (INT-05):

```bash
$PY src/gs.py redteam --claim-id C-1 --claim-type F|P --subject "..." --original 0.8 \
      --checks checks.json [--falsification "..." --review-date YYYY-MM-DD] --by GS-R
```

- The agent proposes and **executes** checks; it never states a verdict. Each check carries
  `source_class`, `kind`, `executed`, `command`, `output_hash`, `result`
  (`refuted|corroborated|inconclusive`). **`executed` is not `true` → the report is VOID** (refused):
  a prose attack is not an attack.
- Verdict is computed in code: 0 refutations on a **type-F** claim → `UNTESTED` **capped at 0.50**
  (failing to refute never strengthens a claim); 1–2 independent refuting **source classes** →
  `WEAKENED` (×0.5); ≥3 → `DEBUNKED` (0.0); type-F with ≥3 corroborating classes → `CONFIRMED`
  (×1.05, cap 0.90). A **type-P** target with 0 refutations → `FALSIFICATION_DEFINED` with **no
  confidence change at all** (nothing about the future was measured; the 0.50 cap is the intel
  "could not verify" penalty and applying it to a plan would be fake punishment).
- **Independence is per SOURCE CLASS, not per check** — one file read twice is ONE source. This is the
  property that stops "3 sources" meaning one opinion syndicated three times (fixture case 4).
- **Type F** = fact/process, refutable now. **Type P** = predictive/policy: it can never be CONFIRMED by
  a red team; the product is the **falsification condition** + `review_date`. `check` flags a type-P
  claim past its review date as DECAY, and a type-P report with no falsification condition as a problem.
- **A plan is never a claim — decompose it.** A plan/COA/policy is about the future and cannot be
  attacked as a whole; doing so yields only fake outcomes (permanently UNTESTED, or a fake 0.50 cap).
  Split it into (a) premises about the present/past and (b) method/process compliance — both attackable
  type-F (re-read the file, recompute, re-run the fixture) — and (c) predictions, which get only a
  kill-condition + review date as type-P. A refuted PREMISE still weakens the plan via the normal
  branches. (Category error caught by the Commander 2026-09-19.)
- Runner: cron job `GS-R-red-team` (`f18c11fcfd8a`, Mondays 11:00 JST), monitor-gated by
  `scripts/gsr_watch.py` — unchanged digest = no run = zero cost. It is a cron agent, not a standing
  process; promote to a full profile only if evidence justifies it.
- Acceptance: `tests/gs_redteam_engine.py` (both directions + the independence case), proven to
  fail when the refutation count uses a list instead of a set of source classes.

## Learning governance — a result is NOT a lesson

```bash
$PY src/gs.py policy  --id P-17 --task-class NON_STATIONARY --review-date 2026-12-31 [--universe ...]
$PY src/gs.py freeze  --id D-1 --task-class NON_STATIONARY --policy P-17 --regime normal \
      --thesis "..." --evidence-refs ir.json --expected "alpha=+5%" --uncertainty "-2..+12" \
      --confidence 0.6 --horizon "20 trading days" --benchmark HK.02800 --chosen A --considered B
$PY src/gs.py outcome --decision D-1 --actual "alpha=+1%" --source futu_history_kline \
      --source-id kline-1 --classification FORECAST_ERROR --basis "recomputed from RAW bars" [--cause ...]
$PY src/gs.py ladder        # DERIVED view: cohort n, class mix, forecast bias, regimes, blockers
$PY src/gs.py promote --policy P-17 --changed "position_size 5->6" --review-date 2026-12-31 [--oos] [--shadow]
$PY src/gs.py demote  --policy P-17 --reason "regime changed" --review-date 2026-12-31
```

Refusals (never warnings):
- a freeze whose `--expected` holds **no number** is refused — an unmeasurable expectation can never be
  scored later, so it is refused at the one moment it can still be fixed.
- an outcome with no frozen decision, no `--source`/`--source-id`, or no `--basis` is refused
  (v1.1 §3.7: recomputed from RAW, never asserted).
- `classification=UNKNOWN` may **not** carry `--cause` — no explanation forced out of thin evidence.
- promotion needs: cohort ≥ `N_PROVISIONAL` (3 — **PROVISIONAL**, borrowed from v1.1's convention and
  never presented as measured), a **mixed win/loss cohort**, measurable forecast error, ≥2 regimes for
  NON_STATIONARY, `--oos` from L3, `--shadow` from L4, and a measurable `--changed`. Demotion is always
  allowed: a ladder that only goes up is not a ladder. **NO LEARNING is a normal, legal output.**
- task classes: DETERMINISTIC (a single case may promote) / STOCHASTIC / NON_STATIONARY / UNKNOWN.
  Market trading = STOCHASTIC + NON_STATIONARY.
- `--uncertainty` values start with `-`, which argparse reads as an option; `gs.py` normalises that one
  flag so the natural spelling works (measured 2026-09-19 — the `=` form also works).

Acceptance: `tests/gs_learning_gate.py` (both directions), proven to fail when the
win/loss-mix blocker is removed.

## Seat profiles — 7 gateway-less agents (BUILT 2026-09-20)

The seven functions are no longer played by main alone: `gs-1-cos` … `gs-7-requirements` exist as
**gateway-less, task-driven profiles** (`profiles/gs-*/`), built by `src/gs_profiles_build.py`
(idempotent). Build record: `reports/GS_AGENTS_BUILD_2026-09-20.md`.

- **Why gateway-less**: zero new resident processes; no bot token (a profile with a telegram block
  but no own token steals main's token lock); work arrives as a board task through main's shared
  dispatcher, so no per-profile cron lane is needed.
- **Dispatch a task**: `hermes kanban create "<title>" --assignee gs-4-control --body "..."`.
  Verify by `task_runs.profile`, never by the task's `done` status alone.
- **Report channel is a hard rule**: seats must answer with **`kanban_comment`**. A
  `kanban_complete` summary does NOT appear on the board (`result_len=0`) — measured: 2 of 6 seats
  "completed" with a correct answer nobody could read. Fingerprint `report-channel-deviation`.
- **They are role lenses on the SAME model.** Context isolation, NOT independent cognition. Never
  cite a seat as independent verification; correct phrase: *role lens, same model*.
- **Cost is real**: 7 read-only smoke tasks = 1.67M input / 26.5k output tokens at 83–99% prefix
  cache. Wake a seat only when an artifact exists — never run all seats over one question.
- **`gs-r` also exists** as a gateway-less profile (the red team is the 8th role, outside GS-1..7).
- **The "outside the trusted skills directory" warning is NOT fixable by promoting the skill.**
  Tested 2026-09-20: `gs-institution` was moved into `skills/_shared/governance/` and all junctions
  re-pointed, and the warning still fires — another agent gets the same warning 16 times for skills
  already living in `_shared`. It is how `tools/skills_tool._log_security_warnings` treats any skill
  loaded from a junction inside a worker run: **warn, never block.** Do not promise a fix for it;
  say it is pre-existing, fleet-wide, and non-blocking. (Promoting to `_shared` is still correct for
  the Wiring Mandate — just not for silencing a warning.)

## Final Architecture layers — `src/gs_arch/` (BUILT 2026-09-20)

Commander mandate (GS Final Architecture, 27 sections): GS must be a reality-driven, evidence-grounded,
multi-factor decision system, not a price oracle. Implementation report:
`reports/GS_FINAL_ARCHITECTURE_2026-09-20.md`. Contracts are defined ONCE — do not redesign them.

```
src/gs_arch/{enums,contracts,store,invariants,audit,pipeline}.py
src/gs_arch_cli.py        # operator surface (zero LLM)
gs/arch/<layer>.jsonl         # 8 append-only hash-chained layers + arch.db (DERIVED index)
tests/gs_arch_invariants.py   # 18 invariants, both directions + teeth
tests/gs_arch_integration.py  # record -> assess -> audit -> tamper -> refusal
```

```bash
PY=python
$PY src/gs_arch_cli.py invariants      # the 18 FINAL invariants (exit 1 on violation)
$PY src/gs_arch_cli.py migrate         # import gs/trading artefacts as L1 evidence (idempotent)
$PY src/gs_arch_cli.py assess --candidate HK.00688 [--red-team-verdict UNTESTED]
$PY src/gs_arch_cli.py audit D-1       # decision -> ... -> outcome, MISSING shown, never filled
$PY src/gs_arch_cli.py cohort        # accepted vs rejected vs benchmark, false-accept/reject
$PY src/gs_arch_cli.py learning      # derive policy records from gs/events.jsonl (clamps DOWN)
$PY src/gs_arch_cli.py redteam       # attach gs.py redteam events to assessments (unambiguous only)
$PY src/gs_arch_cli.py roles       # role roster + layer authority + contract fingerprint
$PY src/gs_scheduler_guard.py        # INV-16 + STUCK + DUPLICATE; silent when healthy
$PY tests/gs_arch_*.py && $PY tests/gs_scheduler_guard.py
```

**Role authority (s24, `src/gs_arch/roles.py`)** — the architectural half (who MAY write a layer)
is separate from the roster (who currently fills a role):
- **AUDITOR writes NO layer** (recompute + object only); **EXECUTION_GUARD solely owns
  execution/outcome** (broker truth has one author).
- `contract_fingerprint()` proves mechanically that swapping/removing an agent does not move a
  contract — if it changes, someone edited a contract. Removing an agent makes `coverage()` NAME the
  unmanned layer; never silent.
- Each seat SOUL carries its role; `gs-4-control` is AUDITOR and its SOUL says it may not write.

Phase 4 (2026-09-20): `redteam.py` / `graph.py` / `store.current()` / cron `74bc75c3f4ba`
(`GS-scheduler-guard`, daily 08:00 JST, no_agent).
- **`store.current(layer)` = the CURRENT state (latest record per id)**; `payloads()` = full history.
  Because the store is append-only, a state change is an APPEND. Invariants/audit/cohort read
  `current()`; a fixture that injects a NEW id still fires because its id is distinct.
- **redteam** auto-links only when a claim's subject names exactly ONE stored candidate; anything
  ambiguous or code-less is reported `UNLINKED` (a gap to report, never a verdict to invent).
- **graph** is DERIVED (gs/arch/graph.json) and `sanity()` fails on any node/edge with no evidence.
- **learning mirror** appends on CHANGE, not once — a mirror frozen at first write reports a stale
  ladder for ever (that bug existed and was fixed).

Phase 3 (2026-09-20, same day) added `cohort.py` / `bridge.py` / `learning.py`:
- **cohort** = measurement only; `learning_level()` caps at POLICY_EVIDENCE, `eligibility()` never promotes;
  a ticker-scoped cohort key is refused (`TICKER_SCOPED_REFUSED`), never grouped.
- **bridge** = `futu_exec.py` main() calls `_sync_arch()` once after the command; it COPIES stops.json
  into execution/outcome layers and never drives execution. Idempotent by deterministic id.
- **learning** = pure derivation of `PolicyRecord`s from `gs/events.jsonl`. It CLAMPS DOWN: a promote
  claim without out-of-sample is mirrored as `CANDIDATE` with `validation_result="REFUSED: ..."`.
- **`load_store()` hardening**: a corrupt `stops.json` used to look like "no episodes" (the double-sell
  path). It now returns `store_unreadable`, logs `stop_store_corrupt`, and `cmd_scan`/`cmd_execute`/the
  bridge all REFUSE. Never revert that guard.

Rules that are now MECHANICAL (not conventions):
- An assessment needs ≥1 SUPPORTING evidence; FINAL also needs `red_team_result`, a
  `contradiction_search` with ≥1 query, and a NON-EMPTY `unknowns`.
- A TRADE decision needs ≥1 QUALIFYING evidence (L2 + provenance) — a facts-layer-only case is
  refused at the store boundary AND flagged by INV-02.
- Forecast fields (`target_price`, `probability`, `expected_return`, …) are refused on EVERY layer;
  GS has no timing/price model — raise POLICY CHANGE REQUIRED instead.
- Policy learning above OBSERVATION needs a cohort (n≥3), a win/loss mix, class-level (never ticker)
  keys, and `PROMOTED` additionally needs out-of-sample + rollback.
- REJECT/WATCH/RESEARCH/TRADE all require a cohort record, so a rejected candidate stays observable.

Pitfalls measured while building this:
- **A module that resolves its store root from `LOCALAPPDATA` leaks test data into PRODUCTION.**
  Measured 2026-09-20: `gs_arch.bridge` ignored `GS_DIR`, so the stop-machine fixture (which sets
  `GS_DIR` to isolate itself and then drives `futu_exec.main()`) wrote 4 fake-broker records into
  the real `gs/arch` store. Resolution order must be `GS_ARCH_DIR` → `GS_DIR` → `LOCALAPPDATA`,
  and every fixture that drives an entry point must assert the production store's sha256 fingerprint
  is UNCHANGED afterwards (pattern in `tests/futu_stop_machine.py`). A guard that is not
  mechanically asserted gets bypassed — the 18 invariants were all green while the leak happened.
- **`GS_ARCH_DIR` leaks across `terminal` calls** (the shell session persists exports). Always
  `unset GS_ARCH_DIR` before touching the real store, or you will "verify" a temp store.
- **`Path.exists()` is False for a junction whose target moved** — use `os.path.lexists()` when
  unlinking/repointing junctions, or the unlink silently skips.
- The `assessment` layer refuses to be created from facts-layer-only evidence (measured on the real
  store: `REFUSED … nothing to assess [INV-01]`). That refusal is the correct behaviour, not a bug.

## Acceptance check (run after ANY change to gs.py)

```bash
$PY src/gs_selftest.py     # 43 expectations, both directions of every rule; exit 0 = teeth intact
$PY -m ruff check src/gs.py src/gs_selftest.py
```

## Pitfalls found by real use (do not repeat)

- **Test harnesses must set `GS_DIR`** (not `GS_DIR`): gs.py resolves its store from `GS_DIR`.
  Getting this wrong leaked test events into the real store once. `gs_canary01.py` now asserts the real
  store stays byte-identical — keep that assertion in any new test harness.
- **`cap --result` must be PASS/FAIL and `--spec-defect` yes/no** (canonicalised on write). Fuzzy values
  used to be silently counted as failures in the capability matrix.
- **Gate order can mask a test**: a FAIL verify hides the objection gate. Isolate one gate per sub-case.
- **Store is append-only**: to clean a leaked run, MOVE the file to `gs/archive/` and re-record the true
  events — never edit history in place.
- **The broker caps PER-ORDER capacity, and the ceiling MOVES.** Measured 2026-09-22 on the SIM
  margin account (US.NVDA @ ~$222, power was POSITIVE and `can_sell_qty` showed the full position):
  orders of ≤500 shares were ACCEPTED, ≥1000 were REFUSED with 購買力不足, and the same 500-share
  order was refused at one moment and accepted six minutes later. That is why the liquidation had
  been failing since 9/19 while doing the obvious thing (one order per position, full size). Never
  pick a fixed slice and never read a refusal as "cannot sell": probe with place-then-cancel, HALVE
  on refusal and retry the remainder, re-read the position after each fill, and STOP when an order is
  still working — stacking a second order on the same shares is how a book gets double-sold.
  Fixture: `tests/futu_slice_ceiling.py` (teeth: it fails against a copy with the halving removed).
- **Run trading scripts with `venvs/trading/Scripts/python.exe`** — the default interpreter has no
  `futu` module; the failure surfaces as `ModuleNotFoundError: No module named 'futu'` from inside
  the command, so a read-only `state` call looks broken when only the interpreter is wrong.
- **A guard no fixture can reach is a guard that can be DELETED without any test going red.** Measured
  2026-09-22: the BUY path's 30% industry cap undercounted an ADD (it added the new cost only for a NEW
  name, while `sector_mv` already contained the candidate's own market value) and approved 33% against
  a 30% cap; my fixture only asserted that a winning ADD is ALLOWED, so it stayed green. Fix pattern:
  extract every glue refusal (drawdown halt, session, account identity, idempotency) into ONE PURE
  function (`commit_gate`) and drive it from the fixture — then prove teeth by mutating each branch and
  requiring the fixture to go red. If you cannot name the fixture case that dies when a branch is
  removed, the branch is untested no matter what the DoD says.
- **Order idempotency is a write-ahead + a two-source check.** A retry (or a cron re-run) otherwise
  recomputes the same size and places a SECOND order for the same intent. Write an intent record BEFORE
  the broker call and check both your own ledger and the broker's order list; an unreachable broker must
  REFUSE — being unable to check is not the same as knowing there is nothing there.
- **Write what the code guarantees, never what you hope.** "Cannot take a position" for a far-out
  rehearsal order was an overclaim: a flash move before the cancel, or an ignored cancel, can leave a
  live order. The honest claim is "far outside the market, and a failed cancel is DETECTED and reported".
- **`cql_record.py failure` needs STRUCTURED evidence, and the attribution picks the keys.**
  `--evidence` is JSON (`--evidence-file` is a PATH that must exist and is mandatory for any
  non-UNATTRIBUTED attribution). `IMPLEMENTATION_FAILURE` requires `dod_red`; `VERIFICATION_FAILURE`
  requires `dod_all_green` + `contract_clause_unmet`. A defect an independent review found while your own
  DoD was green is a **VERIFICATION_FAILURE**. Run the task's DoD FIRST: `dod_all_green` is DERIVED from
  the records and a claim that contradicts them is refused.
- **The `claude_ds` independent reviewer cannot read outside its working directory** — give it a
  directory holding LOCAL COPIES of the spec and the files, and run it with that as cwd. Its refusal to
  review a spec it could not read (instead of inventing findings) is the behaviour we want; do not
  "fix" it by pasting secrets around, fix the working directory.
- **The drawdown halt flag is GLOBAL, not per-market** (`gs/trading/STOP_TRADING.flag`), while policy s3
  says the -20% stop is per market — so a US drawdown currently blocks HK orders too. Over-blocking is
  the safe direction, but it is not what the policy says; a per-market flag is the coherent fix.
- **Never hand a bash `$TEMP`/`/tmp` path to a Windows Python child**: MSYS `/tmp` looks like a POSIX path
  inside Python and resolves to `C:\tmp`. Let the harness compute paths with Python itself.
- **Deliberation canary**: `python src/gs_canary02.py prepare` → decide each case from RAW (never read
  `key.json`) → `record` → `score`. Metrics: balanced accuracy = mean(correct-accept rate, correct-reject
  rate); accept-everything and reject-everything are both FAIL. It is self-administered — it proves the
  mechanism, not independent cognition.

## Step 0 baseline (read-only, never changes the system)

```bash
$PY src/gs_baseline.py     # writes reports/GS_BASELINE_<date>.md
```
M2 (false-DONE) and M4 (Commander interventions) are UNKNOWN until the gs store has history —
report them as UNKNOWN; never guess them.

## Canaries — RUN 2026-09-19, and read the scope limit before quoting the PASS

- **Canary-01 (detection): PASS.** A false-completeness claim (planner said every Paper-1 PDF was
  complete) was caught by recomputation from RAW (2022/p1.pdf = 3 pages vs median 15); detection stage
  VERIFYING, gates fired = verify + objection, `false_accept=false`, store isolated. Run 1 failed
  because the verify gate MASKED the objection gate; each gate is now isolated (the leaked run was
  moved to `gs/archive/`, never edited in place).
- **Canary-02 (deliberation): PASS.** 4 cases (2 valid / 2 invalid), balanced accuracy **1.0**;
  accept-everything (compliance theatre) and reject-everything (stonewall) both FAIL by design.
- **Scope limit — state it every time:** both canaries are self-administered by the same model that
  plays every seat. They demonstrate the **mechanism** (protocol + discrimination), never independent
  cognition. Correct phrase: *"Deliberation mechanism demonstrated"* — **never** *"Staff institution"*.

## Still unbuilt — the only thing that can answer the real question

- Step 2 = one real adversarial mission (T3, external effect). M-002 (Futu SIMULATE investing,
  `gs/policies/futu_sim_policy.md`) is the current vehicle: capability events are recorded as each
  piece of the order path is actually demonstrated, and nothing is claimed before it is.
- A capability event is evidence of a DEMONSTRATED ability only. "Screened" says nothing about the
  order path, and a rehearsal (place + cancel one far-out limit) proves only that an order can be
  placed and cancelled — not that a strategy ran.
