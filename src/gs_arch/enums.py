"""Enumerations for the GS architecture contracts. Values are strings so they survive JSONL round-trips.

Taxonomies marked EXTENSIBLE accept unknown values and record them as CUSTOM:<value> instead of
rejecting them — the mandate requires an extensible factor taxonomy, not a closed one [s4].
"""
from __future__ import annotations

from enum import Enum


class _Str(str, Enum):
    def __str__(self) -> str:      # so f-strings and JSON both give the bare value
        return self.value


class SourceType(_Str):
    """Where an evidence item came from. L1/L2 split is the policy's information layering [policy s1B]."""
    API_FACTS_LAYER = "API_FACTS_LAYER"      # broker/API numbers (L1)
    FILING = "FILING"                        # filings, annual reports, exchange notices
    OFFICIAL_STATEMENT = "OFFICIAL_STATEMENT"  # regulator/government/central bank
    INDUSTRY_DATA = "INDUSTRY_DATA"          #行业协会/产销/价格指数
    NEWS_REPORT = "NEWS_REPORT"
    RESEARCH_NOTE = "RESEARCH_NOTE"
    INTERNAL_ANALYSIS = "INTERNAL_ANALYSIS"  # GS's own derivation (L3)
    BROKER_READBACK = "BROKER_READBACK"      # execution truth
    OBSERVATION = "OBSERVATION"              # GS's own measurement


class ClaimType(_Str):
    """Mandatory separation [s23]. A claim may never silently change type."""
    FACT = "FACT"
    INTERPRETATION = "INTERPRETATION"
    ASSUMPTION = "ASSUMPTION"
    HYPOTHESIS = "HYPOTHESIS"
    DECISION = "DECISION"
    OUTCOME = "OUTCOME"

    @classmethod
    def upgrades_to_fact(cls) -> tuple:
        """Types that must NEVER be presented as FACT without new primary evidence."""
        return (cls.INTERPRETATION.value, cls.ASSUMPTION.value, cls.HYPOTHESIS.value)


class EvidenceClass(_Str):
    SUPPORTING = "SUPPORTING"
    CONTRADICTING = "CONTRADICTING"
    NEUTRAL = "NEUTRAL"
    UNKNOWN = "UNKNOWN"


class FactorClass(_Str):
    """EXTENSIBLE taxonomy [s4]. Additional classes are accepted as CUSTOM:<name>."""
    GEOPOLITICS = "GEOPOLITICS"
    INTERNATIONAL_AFFAIRS = "INTERNATIONAL_AFFAIRS"
    WAR_CONFLICT = "WAR_CONFLICT"
    REGULATION = "REGULATION"
    LAW_POLICY = "LAW_POLICY"
    MACRO = "MACRO"
    INDUSTRY = "INDUSTRY"
    SUPPLY_CHAIN = "SUPPLY_CHAIN"
    COMPANY = "COMPANY"
    FUNDAMENTALS = "FUNDAMENTALS"
    DEMAND = "DEMAND"
    LABOR_EMPLOYMENT = "LABOR_EMPLOYMENT"
    COMPETITION = "COMPETITION"
    CAPITAL_STRUCTURE = "CAPITAL_STRUCTURE"
    MARKET_STRUCTURE = "MARKET_STRUCTURE"
    OTHER = "OTHER"


class AssessmentState(_Str):
    DRAFT = "DRAFT"
    CONTRADICTION_SEARCHED = "CONTRADICTION_SEARCHED"
    RED_TEAMED = "RED_TEAMED"
    RECONCILED = "RECONCILED"
    FINAL = "FINAL"
    UNRESOLVED = "UNRESOLVED"        # a legal, reportable end state [s8]


class DecisionType(_Str):
    """The four legal decisions [s9]. BUY/SELL alone is not a decision model."""
    RESEARCH = "RESEARCH"
    WATCH = "WATCH"
    REJECT = "REJECT"
    TRADE = "TRADE"


class ExecutionState(_Str):
    MONITORED = "MONITORED"
    STOP_TRIGGERED = "STOP_TRIGGERED"
    SELL_SUBMITTED = "SELL_SUBMITTED"
    BROKER_ACCEPTED = "BROKER_ACCEPTED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILL_CONFIRMED = "FILL_CONFIRMED"
    NOT_FILLED = "NOT_FILLED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"
    SKIPPED_ALREADY_WORKING = "SKIPPED_ALREADY_WORKING"
    REFUSED_POLICY_WINDOW = "REFUSED_POLICY_WINDOW"
    HALTED_STOP_TRADING = "HALTED_STOP_TRADING"

    @classmethod
    def resolved(cls) -> tuple:
        """Only these end an EPISODE. NOT_FILLED / PARTIALLY_FILLED / UNKNOWN do not [s17]."""
        return (cls.FILL_CONFIRMED.value,)

    @classmethod
    def blocks_resubmit(cls) -> tuple:
        """States in which no new order may be submitted for the same episode [s16]."""
        return (cls.SELL_SUBMITTED.value, cls.BROKER_ACCEPTED.value,
                cls.PARTIALLY_FILLED.value, cls.UNKNOWN.value,
                cls.SKIPPED_ALREADY_WORKING.value)

    @classmethod
    def requires_readback_first(cls) -> tuple:
        return (cls.UNKNOWN.value,)


class LearningLevel(_Str):
    """Hierarchy [s11]. Promotion is only ever to the next level, never a jump."""
    OBSERVATION = "OBSERVATION"
    PATTERN = "PATTERN"
    POLICY_EVIDENCE = "POLICY_EVIDENCE"
    POLICY_REVIEW = "POLICY_REVIEW"
    POLICY_CHANGE = "POLICY_CHANGE"


class DataLayer(_Str):
    """Separated operational layers [s21] — one append-only file each, plus a derived query index."""
    RAW_EVIDENCE = "raw_evidence"
    NORMALIZED_EVIDENCE = "normalized_evidence"
    ASSESSMENT = "assessment"
    DECISION = "decision"
    EXECUTION = "execution"
    OUTCOME = "outcome"
    COHORT = "cohort"
    POLICY = "policy"

    @classmethod
    def all(cls) -> tuple:
        return (cls.RAW_EVIDENCE.value, cls.NORMALIZED_EVIDENCE.value, cls.ASSESSMENT.value,
                cls.DECISION.value, cls.EXECUTION.value, cls.OUTCOME.value,
                cls.COHORT.value, cls.POLICY.value)


class Role(_Str):
    """Functional roles [s24]. Architecture is constant; the agent filling a role may change."""
    INTELLIGENCE_CONSUMER = "INTELLIGENCE_CONSUMER"
    ASSESSOR = "ASSESSOR"
    RED_TEAM = "RED_TEAM"
    EXECUTION_GUARD = "EXECUTION_GUARD"
    AUDITOR = "AUDITOR"
    LEARNING_ANALYST = "LEARNING_ANALYST"


def as_custom(value: str, enum_cls) -> str:
    """Return the canonical value, or 'CUSTOM:<value>' for an extensible taxonomy [s4]."""
    try:
        return enum_cls(value).value
    except ValueError:
        return f"CUSTOM:{value}"
