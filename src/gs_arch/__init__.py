"""GS Final Architecture — contracts, layered store, invariants, audit trace.

Target shape (mandate s2), implemented layer by layer:

    WORLD -> ID -> EVIDENCE -> NORMALIZATION -> FACTOR/ENTITY/EVENT GRAPH
      -> MULTI-FACTOR ASSESSMENT -> CONTRADICTION + UNKNOWN -> COA/DECISION
      -> POLICY GATE -> ACTION {RESEARCH|WATCH|REJECT|TRADE} -> EXECUTION -> BROKER
      -> OUTCOME -> COHORT -> PATTERN/POLICY EVIDENCE -> VALIDATION -> POLICY REVIEW

Explicitly NOT: news -> LLM summary -> buy (s2), and NOT a price-prediction model (s7).
"""
from .audit import trace
from .cohort import compute as cohort_compute
from .cohort import learning_speed
from .contracts import (
    Assessment,
    CohortRecord,
    Contract,
    ContractError,
    Decision,
    Evidence,
    ExecutionIntent,
    ExecutionResult,
    Factor,
    Mechanism,
    PolicyRecord,
    now_iso,
)
from .invariants import INVARIANTS, check_all
from .order_budget import authorise, entry_allowance
from .pipeline import (
    build_assessment,
    contradiction_queries,
    link,
    normalize,
    policy_gate,
    render,
)
from .store import LAYER_CONTRACTS, ArchStore, StoreError

__all__ = [
    "INVARIANTS",
    "LAYER_CONTRACTS",
    "ArchStore",
    "Assessment",
    "CohortRecord",
    "Contract",
    "ContractError",
    "Decision",
    "Evidence",
    "ExecutionIntent",
    "ExecutionResult",
    "Factor",
    "Mechanism",
    "PolicyRecord",
    "StoreError",
    "authorise",
    "build_assessment",
    "check_all",
    "cohort_compute",
    "contradiction_queries",
    "entry_allowance",
    "learning_speed",
    "link",
    "normalize",
    "now_iso",
    "policy_gate",
    "render",
    "trace",
]
