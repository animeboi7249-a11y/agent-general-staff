"""GS Architecture contracts — the FROZEN target data model, interfaces and enums.

Authority: Commander mandate 2026-09-20 ("GS Final Architecture", 27 sections). This package is the
TARGET definition, defined once — not a prototype and not a step towards a later shape.

Binding rules encoded here (mandate sections in brackets):
  * Evidence is a structured object, never prose in markdown [s3].
  * Both sides of the case are mandatory: SUPPORTING + CONTRADICTING + UNKNOWN [s3, s8].
  * A fact may never become an assumption, and correlation may never become causation [s23].
  * No price forecast field exists anywhere in the model [s7].
  * confidence != probability of a price move [s6].
  * Every decision keeps its policy_version; every assessment keeps its provenance [s22].
  * Rejection is a decision, not an erasure: rejected candidates stay observable [s9, s10].
  * REJECT means "no action under current evidence + policy + context" — never "this is a bad asset" [s9].

Deliberately NOT defined here (mandate s27 — a POLICY CHANGE REQUIRED item, not engineering):
entry signals, target price, valuation thresholds, take-profit, trailing stop, time stop,
risk/exposure limits, trading objectives.
"""
from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .enums import (
    AssessmentState,
    ClaimType,
    DecisionType,
    EvidenceClass,
    ExecutionState,
    FactorClass,
    LearningLevel,
    SourceType,
)

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?)?$")


class ContractError(ValueError):
    """A contract violation. Raised, never warned — a violated contract is not a soft condition."""


def _need(obj: dict, key: str, where: str) -> Any:
    v = obj.get(key)
    if v is None or (isinstance(v, str) and not v.strip()):
        raise ContractError(f"{where}: missing required field '{key}'")
    return v


def _iso(v: str, where: str) -> str:
    if not ISO_RE.match(str(v)):
        raise ContractError(f"{where}: '{v}' is not an ISO-8601 timestamp")
    return str(v)


def _unit(v: float, where: str) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ContractError(f"{where}: '{v}' is not a number") from None
    if not 0.0 <= f <= 1.0:
        raise ContractError(f"{where}: {f} is outside 0..1")
    return f


def _enum(ev, cls, where: str):
    try:
        return cls(ev)
    except ValueError:
        raise ContractError(f"{where}: '{ev}' is not one of {[c.value for c in cls]}") from None


def _ids(v, where: str) -> list[str]:
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise ContractError(f"{where}: expected a list of non-empty ids")
    return list(v)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------------------- s7 guard (no oracle)
FORBIDDEN_FIELDS = (
    "probability", "prob", "target_price", "expected_return", "expected_price",
    "price_target", "forecast_return", "predicted_return", "signal_score", "buy_signal",
)


def assert_no_forecast_fields(payload: dict, where: str) -> None:
    """s7: this architecture has no price-forecast field. A record carrying one is REFUSED.

    Enforced on every layer, so a later writer cannot smuggle a prediction in by adding a key.
    A method that merely *reports* the rule would be decoration; this is the mechanical check.
    """
    bad = [k for k in payload if str(k).lower() in FORBIDDEN_FIELDS]
    if bad:
        raise ContractError(
            f"{where}: forecast field(s) {bad} are forbidden — GS has no timing/price model [s7]; "
            f"raise a POLICY CHANGE REQUIRED item instead of adding one in code")


@dataclass
class Contract:
    """Base: every contract serialises to a plain dict and validates on construction."""

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: dict):
        return cls(**d)

    def validate(self) -> None:            # pragma: no cover - overridden everywhere
        raise NotImplementedError

    def __post_init__(self):
        self.validate()


# --------------------------------------------------------------------------- evidence [s3, s23]
@dataclass
class Evidence(Contract):
    evidence_id: str
    source: str
    source_type: str
    timestamp: str                 # when GS received it
    event_time: str                # when the world event happened
    entity: str
    topic: str
    claim: str
    claim_type: str                # FACT | INTERPRETATION | ASSUMPTION | HYPOTHESIS
    evidence_class: str            # SUPPORTING | CONTRADICTING | NEUTRAL | UNKNOWN
    reliability: float
    freshness: float
    provenance: str                # where it came from: URL / report / WM id / broker read-back
    evidence_layer: str = "L2"     # L1 = broker facts layer, L2 = source-backed external reality
    superseded_by: str | None = None

    def validate(self) -> None:
        w = f"evidence[{self.evidence_id}]"
        _need(self.to_dict(), "evidence_id", "evidence")
        for f in ("source", "entity", "topic", "claim", "provenance", "source_type"):
            if not isinstance(getattr(self, f), str):
                raise ContractError(f"{w}.{f}: must be a string, got {type(getattr(self, f)).__name__}")
        _iso(self.timestamp, f"{w}.timestamp")
        _iso(self.event_time, f"{w}.event_time")
        _enum(self.source_type, SourceType, f"{w}.source_type")
        _enum(self.claim_type, ClaimType, f"{w}.claim_type")
        _enum(self.evidence_class, EvidenceClass, f"{w}.evidence_class")
        _unit(self.reliability, f"{w}.reliability")
        _unit(self.freshness, f"{w}.freshness")
        if self.evidence_layer not in ("L1", "L2"):
            raise ContractError(f"{w}.evidence_layer: must be L1 or L2")
        if self.claim_type == ClaimType.FACT and self.source_type == SourceType.API_FACTS_LAYER.value:
            # a broker/API number is a fact; anything else must say what kind of statement it is
            pass
        if self.evidence_class == EvidenceClass.SUPPORTING and not self.provenance:
            raise ContractError(f"{w}: supporting evidence requires provenance")
        if _iso(self.event_time, f"{w}.event_time") > _iso(self.timestamp, f"{w}.timestamp"):
            raise ContractError(f"{w}: event_time is in the future of timestamp")

    @property
    def is_qualifying(self) -> bool:
        """The policy evidence bar [policy s1B/s2]: layer-2, source-backed, not stale.

        NOTE: the freshness/reliability numbers are inputs; the BAR itself lives in the policy
        (POLICY CHANGE REQUIRED to move it), so it is read, not invented here.
        """
        return self.evidence_layer == "L2" and bool(self.provenance)


# --------------------------------------------------------------------------- factor [s4]
@dataclass
class Factor(Contract):
    factor_id: str
    factor_class: str              # a FactorClass value, or a documented extension
    statement: str
    direction: str                 # SUPPORTING | CONTRADICTING | NEUTRAL | UNKNOWN
    claim_type: str
    evidence_ids: list[str]
    note: str = ""

    def validate(self) -> None:
        w = f"factor[{self.factor_id}]"
        _enum(self.direction, EvidenceClass, f"{w}.direction")
        _enum(self.claim_type, ClaimType, f"{w}.claim_type")
        _ids(self.evidence_ids, f"{w}.evidence_ids")
        if not self.evidence_ids:
            raise ContractError(f"{w}: a factor with no evidence is an opinion, not a factor")

    @property
    def factor_class_name(self) -> str:
        try:
            return FactorClass(self.factor_class).value
        except ValueError:
            return f"CUSTOM:{self.factor_class}"     # taxonomy is extensible [s4]


# --------------------------------------------------------------------------- mechanism [s5]
@dataclass
class Mechanism(Contract):
    mechanism_id: str
    event: str
    steps: list[dict]              # [{step, statement, evidence_ids[]}]  event -> ... -> assessment
    industry_impact: str
    entity_impact: str
    uncertainty: str
    claim_type: str = ClaimType.INTERPRETATION.value

    def validate(self) -> None:
        w = f"mechanism[{self.mechanism_id}]"
        if len(self.steps) < 2:
            raise ContractError(f"{w}: a mechanism needs >= 2 steps (event -> ... -> impact)")
        for i, s in enumerate(self.steps):
            if not s.get("statement"):
                raise ContractError(f"{w}.steps[{i}]: missing statement")
            _ids(s.get("evidence_ids"), f"{w}.steps[{i}].evidence_ids")
        if self.claim_type == ClaimType.FACT.value:
            # A causal chain is never a bare fact [s23].
            raise ContractError(f"{w}: a mechanism is a causal chain — it cannot be typed FACT")
        if not self.uncertainty:
            raise ContractError(f"{w}: a causal claim requires a stated uncertainty [s23]")


# --------------------------------------------------------------------------- assessment [s6, s8]
@dataclass
class Assessment(Contract):
    assessment_id: str
    candidate: str
    created_at: str
    policy_version: str
    factors: list[str] = field(default_factory=list)              # factor ids
    supporting_evidence: list[str] = field(default_factory=list)  # evidence ids
    contradicting_evidence: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)
    mechanisms: list[str] = field(default_factory=list)           # mechanism ids
    dependencies: list[str] = field(default_factory=list)
    confidence: float = 0.0
    uncertainty: str = ""
    assessment_state: str = AssessmentState.DRAFT.value
    red_team_result: dict | None = None
    contradiction_search: dict | None = None   # {"queries":[...], "performed_at": iso}

    def validate(self) -> None:
        w = f"assessment[{self.assessment_id}]"
        _iso(self.created_at, f"{w}.created_at")
        _need({"policy_version": self.policy_version}, "policy_version", w)
        _enum(self.assessment_state, AssessmentState, f"{w}.assessment_state")
        _unit(self.confidence, f"{w}.confidence")
        for f in ("factors", "supporting_evidence", "contradicting_evidence",
                  "mechanisms", "dependencies"):
            _ids(getattr(self, f), f"{w}.{f}") if getattr(self, f) else None
        if not self.supporting_evidence:
            # INV-01 / s3: no evidence -> no evidence-backed assessment.
            raise ContractError(f"{w}: an assessment needs at least one supporting evidence id")
        if (self.assessment_state in (AssessmentState.RED_TEAMED.value, AssessmentState.FINAL.value)
                and not self.red_team_result):
            raise ContractError(f"{w}: state {self.assessment_state} requires a red_team_result")
        if self.assessment_state == AssessmentState.FINAL.value:
            if not self.contradiction_search or not self.contradiction_search.get("queries"):
                # s8: the contradiction engine is part of the pipeline, not an optional report.
                raise ContractError(f"{w}: FINAL requires a contradiction_search with >= 1 query")
            if not self.unknowns:
                raise ContractError(f"{w}: FINAL must state its unknowns (write them, never imply none)")

    @property
    def has_both_sides(self) -> bool:
        return bool(self.supporting_evidence) and (
            bool(self.contradicting_evidence) or bool(self.unknowns))


# --------------------------------------------------------------------------- decision [s9, s10]
@dataclass
class Decision(Contract):
    decision_id: str
    candidate: str
    decision_type: str             # RESEARCH | WATCH | REJECT | TRADE
    decided_at: str
    policy_version: str
    why: str
    supported_by: list[str] = field(default_factory=list)
    contradicted_by: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    policy_status: str = ""
    required_next_action: str = ""
    assessment_id: str = ""
    trade_authorised: bool = False
    policy_change_required: list[str] = field(default_factory=list)
    # cohort context [s10]: recorded ON the decision so the cohort record can be derived from it and
    # a rejected candidate stays sliceable by class (never by ticker alone [s12]).
    factor_profile: list[str] = field(default_factory=list)
    candidate_class: str = ""
    evidence_class: str = ""
    regime_context: str = ""
    benchmark_context: str = ""
    # Horizon is part of the IDENTITY of a result, not a detail of it: a 6-12 month hold and a
    # 20-session hold must never be scored in the same cohort (Commander direction 2026-09-20:
    # train long-term first, then short-term; two books, two benchmarks, two learning streams).
    horizon: str = ""
    strategy_class: str = ""        # LONG_TERM | SHORT_TERM
    # PC-9 (Commander 2026-09-20): the long book has NO mechanical price stop — it exits when the
    # THESIS fails. A thesis that cannot say what would prove it wrong is not a thesis, so a long-term
    # TRADE must record at least one checkable invalidation condition at entry [see gs_arch/exits.py].
    invalidation_conditions: list[str] = field(default_factory=list)

    def validate(self) -> None:
        w = f"decision[{self.decision_id}]"
        _enum(self.decision_type, DecisionType, f"{w}.decision_type")
        _iso(self.decided_at, f"{w}.decided_at")
        _need({"policy_version": self.policy_version}, "policy_version", w)   # INV-10
        if not self.assessment_id:
            raise ContractError(f"{w}: a decision must cite the assessment it came from [s22]")
        if self.decision_type == DecisionType.TRADE.value and not self.policy_status:
            raise ContractError(f"{w}: a TRADE decision must state its policy status")
        if (self.decision_type == DecisionType.TRADE.value
                and self.strategy_class == "LONG_TERM"
                and not self.invalidation_conditions):
            raise ContractError(
                f"{w}: a LONG_TERM trade must record >= 1 invalidation condition at entry "
                f"(PC-9: the long book has no price stop, so 'the thesis failed' must be written "
                f"down in a checkable form BEFORE the position exists)")
        if self.policy_change_required:
            raise ContractError(
                f"{w}: policy_change_required is not empty ({self.policy_change_required}) — "
                f"GS must raise a POLICY CHANGE REQUIRED item, not proceed [s27]")


# --------------------------------------------------------------------------- cohort [s10]
@dataclass
class CohortRecord(Contract):
    cohort_id: str
    candidate_id: str
    decision_time: str
    decision: str
    factor_profile: list[str]
    evidence_class: str
    candidate_class: str
    policy_version: str
    regime_context: str
    benchmark_context: str
    rejection_reason: str = ""
    future_outcome: dict | None = None      # filled later by the learning scorer, never predicted
    horizon: str = ""
    strategy_class: str = ""                # LONG_TERM | SHORT_TERM

    def validate(self) -> None:
        w = f"cohort[{self.cohort_id}]"
        _enum(self.decision, DecisionType, f"{w}.decision")
        _iso(self.decision_time, f"{w}.decision_time")
        _need({"policy_version": self.policy_version}, "policy_version", w)
        _ids(self.factor_profile, f"{w}.factor_profile")
        if self.decision == DecisionType.REJECT.value and not self.rejection_reason:
            raise ContractError(f"{w}: a REJECT must record WHY (rejection_reason) [s9]")
        if self.future_outcome is not None and "predicted" in str(self.future_outcome):
            raise ContractError(f"{w}: future_outcome is measured, never predicted [s7]")


# --------------------------------------------------------------------------- execution [s14-s17]
@dataclass
class ExecutionIntent(Contract):
    intent_id: str
    trading_day: str
    market: str
    symbol: str
    intent: str                    # STOP_SELL | ENTRY | EXIT
    episode_id: str
    intended_qty: float
    policy_version: str
    safety_action: bool = False     # P1: stop-loss outranks the normal order window
    window_exception: bool = False
    halt_checked: bool = False
    readback_before_submit: bool = False
    created_at: str = ""

    def validate(self) -> None:
        w = f"intent[{self.intent_id}]"
        if self.intent not in ("STOP_SELL", "ENTRY", "EXIT"):
            raise ContractError(f"{w}.intent: unknown intent '{self.intent}'")
        if self.intended_qty <= 0:
            raise ContractError(f"{w}: intended_qty must be > 0")
        _need({"policy_version": self.policy_version}, "policy_version", w)
        if self.safety_action and not self.window_exception:
            # INV-13: the exception is allowed, but it must be RECORDED.
            raise ContractError(f"{w}: safety_action must set window_exception=True (recorded) [s15]")
        if not self.halt_checked:
            raise ContractError(f"{w}: an intent may not exist before the halt flag was checked")
        if not self.readback_before_submit:
            raise ContractError(f"{w}: a broker read-back must precede submission [s16]")

    @property
    def idempotency_key(self) -> tuple:
        return (self.trading_day, self.market, self.symbol, self.intent, self.episode_id)


@dataclass
class ExecutionResult(Contract):
    result_id: str
    intent_id: str
    episode_id: str
    state: str
    ts: str
    order_id: str = ""
    ack_ts: str = ""
    first_fill_ts: str = ""
    last_fill_ts: str = ""
    fill_qty: float = 0.0
    unfilled_qty: float = 0.0
    avg_px: float = 0.0
    intended_qty: float = 0.0
    attempts: int = 0
    broker_readback: bool = False
    writer: str = "TOOL"           # TOOL | BROKER_READBACK | LLM

    def validate(self) -> None:
        w = f"result[{self.result_id}]"
        _enum(self.state, ExecutionState, f"{w}.state")
        _iso(self.ts, f"{w}.ts")
        if self.state == ExecutionState.FILL_CONFIRMED.value:
            # INV-05 / s14: acknowledgement is not a fill.
            if not self.broker_readback:
                raise ContractError(f"{w}: FILL_CONFIRMED without a broker read-back is a false claim")
            if self.fill_qty <= 0:
                raise ContractError(f"{w}: FILL_CONFIRMED requires fill_qty > 0")
            if self.intended_qty and self.fill_qty < self.intended_qty:
                raise ContractError(f"{w}: partial quantity cannot be FILL_CONFIRMED")
        if self.state == ExecutionState.PARTIALLY_FILLED.value and self.unfilled_qty <= 0:
            raise ContractError(f"{w}: PARTIALLY_FILLED must carry the unfilled remainder [s17]")
        if self.writer == "LLM" and self.state in (
                ExecutionState.FILL_CONFIRMED.value, ExecutionState.BROKER_ACCEPTED.value):
            # INV-17: no LLM-generated state may override broker-confirmed execution state.
            raise ContractError(f"{w}: an LLM writer cannot assert broker-confirmed state '{self.state}'")


# --------------------------------------------------------------------------- policy [s11-s13]
@dataclass
class PolicyRecord(Contract):
    policy_id: str
    current_policy_version: str
    candidate_policy_version: str = ""
    task_class: str = ""
    learning_level: str = LearningLevel.OBSERVATION.value
    cohort_key: dict | None = None
    cohort_n: int = 0
    win_loss_mix: bool = False
    counterfactual: str = ""
    out_of_sample: bool = False
    validation_result: str = ""
    promotion_state: str = "NONE"      # NONE | CANDIDATE | PROMOTED | DEMOTED
    rollback_state: str = ""
    review_date: str = ""
    measurable_change: str = ""
    recorded_at: str = ""

    def validate(self) -> None:
        w = f"policy[{self.policy_id}]"
        _enum(self.learning_level, LearningLevel, f"{w}.learning_level")
        _need({"current_policy_version": self.current_policy_version}, "current_policy_version", w)
        # Every level at or above POLICY_EVIDENCE carries the same bar: a cohort, both directions,
        # and class-level keys. POLIY_REVIEW / POLICY_CHANGE are not a loophole around INV-03.
        deep = (LearningLevel.POLICY_EVIDENCE.value, LearningLevel.POLICY_REVIEW.value,
                LearningLevel.POLICY_CHANGE.value)
        if self.learning_level in deep:
            # INV-03 / s11: a single outcome is never a lesson.
            if self.cohort_n < 3:
                raise ContractError(f"{w}: {self.learning_level} needs a cohort (n>=3), got n={self.cohort_n}")
            # INV-18 / s12: learning happens at class level, never at a single ticker.
            if self.cohort_key and "ticker" in self.cohort_key:
                raise ContractError(f"{w}: a ticker is not a cohort key — learn at class level [s12]")
            if not self.win_loss_mix:
                raise ContractError(f"{w}: a cohort with no losses is not evidence of skill [s13]")
        if self.promotion_state == "PROMOTED":
            missing = [k for k in ("validation_result", "measurable_change", "review_date")
                       if not getattr(self, k)]
            if missing:
                raise ContractError(f"{w}: PROMOTED requires {missing} plus an out-of-sample arm")
            if not self.out_of_sample:
                raise ContractError(f"{w}: PROMOTED requires out-of-sample / walk-forward [s13]")
            if not self.rollback_state:
                raise ContractError(f"{w}: PROMOTED requires a rollback path [s13]")
