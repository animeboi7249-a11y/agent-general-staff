# Design summary (English)

The design originals in `docs/` are written in Chinese as working review notes. This file is the
English summary of what they decided, so a reader can follow the architecture without translating them.

---

## 1. Why the institution exists

The reform was driven by five failures observed in a running multi-agent fleet. Each is an acceptance
test for the architecture, not a slogan:

1. The system keeps working when the LLM is down (the machine path is independent of the model).
2. A function still executes when the person who normally does it is absent.
3. Authority points at a **record**, not at a chat message.
4. A newcomer can take over by reading the records alone.
5. Completion claims are checkable afterwards without asking the agent that made them.

Root cause identified for all five: **there was no artifact layer** — decisions lived in conversation,
so nothing could be verified, replayed or audited. The mission store is that layer.

## 2. Three legs, peer level

`General Staff (GS)` — decides and verifies. `Intelligence (ID)` — produces evidence.
`Watchdog (WD)` — adversarial review, currently **DORMANT** by decision (declared but inactive).

GS→ID has exactly **one** relation: an **Intelligence Requirement (IR)**. No tasking, no KPI, no method
meddling. GS may *request* LLM analysis from ID but may never switch ID's LLM on or off; that master
switch belongs to the operator. ID's own authorisation line (`authorize <OP-XXX> Y|N`) is separate and GS
must not sign or intercept it.

**IR must be blind**: the request may not contain the expected answer, and ID logs a bias flag when it
does. GS accepts only gated ID products (claim gate / evidence-integrity gate), never raw prose.

## 3. Autonomy and tiers

| | reversible | irreversible |
|---|---|---|
| **internal** (no effect leaves the machine) | act alone | act, but log + rollback path |
| **external** | only inside pre-approved classes | operator signature always |

No spend, no new background process, never sign your own completion.

Tiers T1–T4 (impact × uncertainty): T1/T2 silent, T3 notify, T4 operator signature only. Anything
irreversible or externally effective jumps to T4. Unknown tier rounds **up**. A T4 mission without an
approval record is refused by the state machine — not warned about.

## 4. Seven functions, event-driven

GS-1 Chief of Staff (`cos`), GS-2 plans, GS-3 ops, GS-4 control (AUDITOR — may object, may not write),
GS-5 lessons, GS-6 capability, GS-7 requirements, plus GS-R as the red team. They are **event-driven
roles**, not resident processes: cost is definition cost, not run cost. Only the Chief of Staff holds a
chat token; other seats receive work as tasks.

Every seat carries a **90-day review date**; default is expiry, not permanence. A seat sunsets on zero
triggers in 30 days / 5 missions, zero decision impact, overlap with another seat, replacement by a
script, cost above value, or being UNMANNED. New permanent staff requires operator approval; temporary
cells may be self-authorised with logging.

Removing an agent must never be silent: the role map names the unmanned layer.

## 5. Method

Tiered: R0–R1 missions use 4 steps; R2+ use the full 16. Deliberation is baked in as
**6a CHALLENGE → 6b DELIBERATE → 6c RESOLVE / UNRESOLVED**, and every step produces an artifact.

Success criteria bind to evidence (8 required fields) and include a **Schwerpunkt** (main effort).
Decision criteria are written **before** the courses of action; each unknown carries impact and a
deadline; each assumption carries owner, test method and expiry. 2–3 COAs are produced, and **COA-0
(do nothing) is mandatory**; each COA carries reversibility, tier and its assumption list, with concrete
cost — never "low / medium / high".

## 6. Deliberation that is not theatre

Objections are typed (`SUPPORT`, `CHALLENGE`, `REQUEST_EVIDENCE`, `PROPOSE_ALTERNATIVE`,
`RETURN_FOR_REWORK`, `ABSTAIN`) and carry IDs and states (`OPEN`, `RESOLVED`, `REJECTED_WITH_REASON`,
`CARRIED`, `ESCALATED`).

- An OPEN material objection **blocks COMPLETED**. No forced consensus: `UNRESOLVED` is a legal outcome.
- `ACCEPT` requires at least one **measurable** attribute change (cost / risk / dependencies / tier /
  evidence refs). Rewording does not count — this is the anti-theatre gate.
- Unanimous rejection is **not** treated as rigour: if at least one objection carried evidence refs, the
  case is flagged `DEBATE_THEATRE_SUSPECTED` and gets an extra challenger plus human sampling — never a
  forced accept.
- An accepted objection must survive to mission close; a later silent revert raises
  `OBJECTION_REVERTED` with a written reason.
- Deliberation quality is measured by a **hidden, randomised canary** with equal valid/invalid cases and
  a primary metric of **balanced accuracy**, reported separately as `COMPLIANCE_THEATRE` (accepts
  everything) vs `STONEWALL` (refuses everything).

## 7. Verification ladder

```
Step 0    baseline (five numbers, zero changes)
Step 1.5  Canary-01  detection: a false-completeness claim recomputed from RAW
Step 1.6  Canary-02  deliberation: hidden + randomised + A/B
          → passing earns "deliberation mechanism demonstrated" only
Step 2    one real adversarial mission with an external effect (AAR + fingerprint)
Step 3    3× AAR + capability evidence → only then may anyone discuss a "staff institution"
```

The canaries are **self-administered**: the same model plays every seat. They demonstrate the
*mechanism*, never independent cognition, and the correct phrasing is exactly that.

## 8. Memory and learning

Six memory layers were surveyed; only two were genuinely new (capability matrix, mission store) — the
other four already had carriers, so they were not rebuilt. A **lesson is not a result**: repeated
fingerprints (count ≥2, computed automatically at write time over a controlled root-cause vocabulary)
make a case *eligible for investigation*, not a rule change. Policy promotion needs a cohort (n≥3), a
mixed win/loss record, out-of-sample evidence and a measurable change. **"NO LEARNING" is a legal
output.**

## 9. Capability contract

Section §8 of the reform is a runtime capability contract (8 primitives, each marked
have / missing / not-blocking) so that "we can do X" is always a claim with a named demonstration —
recorded in the capability matrix, with the demonstration named after it.

"Prime Agent" was studied and **not adopted** (overlaps the existing runtime, is not a sandbox, adds a
second framework). Technical capability is explicitly not authority: every spawn, schedule, message and
persistence carries a `mission_id` and an authority level, and background work without a `mission_id` is
a checkable violation.

## 10. What is still unbuilt

Step 2 — one real adversarial mission with an external effect. Everything below it is mechanism;
only Step 2 can say whether the institution works when it is not being demonstrated.
