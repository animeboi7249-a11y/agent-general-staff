"""Cohort computation [s10-s13]: accepted vs rejected vs benchmark, over class-level keys.

This is MEASUREMENT, not learning. It reports what a cohort did; it never promotes a policy. Promotion
lives in the learning gate (cohort n, win/loss mix, out-of-sample, rollback) and is refused below.

Cohort key = (policy_version, candidate_class, evidence_class, regime_context, horizon). A ticker is
NOT a key: learning at ticker level is how "NVIDIA dropped 3%" becomes a rule [s12].

`future_outcome` on a cohort record is filled by the learning scorer AFTER the horizon, and is always
a measurement:
    {"alpha": -1.4, "benchmark": "HK.02800", "window": "2026-09-21..2026-10-19",
     "classification": "FORECAST_ERROR", "source": "futu_history_kline"}
Records without it are counted as "not yet measurable" — never imputed.
"""
from __future__ import annotations

import statistics

from .store import ArchStore

KEY_FIELDS = ("policy_version", "candidate_class", "evidence_class", "regime_context",
              "strategy_class", "horizon")
BAD_CLASSES = ("FORECAST_ERROR", "EXECUTION_DEVIATION")
ACCEPTED = ("TRADE",)
REJECTED = ("REJECT", "WATCH", "RESEARCH")


def key_of(rec: dict) -> tuple:
    """Derive the cohort key. A record whose key carries a ticker is refused rather than grouped."""
    parts = []
    for f in KEY_FIELDS:
        v = rec.get(f) or "UNKNOWN"
        if isinstance(v, str) and ("US." in v or "HK." in v) and f != "benchmark_context":
            return ("TICKER_SCOPED_REFUSED",)
        parts.append(str(v))
    return tuple(parts)


def metrics(rows: list[dict]) -> dict:
    """Compute the cohort metrics. Means AND medians, both signs, plus the UNKNOWN share."""
    measurable = [r for r in rows if (r.get("future_outcome") or {}).get("alpha") is not None]
    unmeasurable = [r for r in rows if r not in measurable]
    alphas = [float((r["future_outcome"] or {})["alpha"]) for r in measurable]

    acc = [r for r in measurable if r.get("decision") in ACCEPTED]
    rej = [r for r in measurable if r.get("decision") in REJECTED]
    cls = {}
    for r in measurable:
        c = (r.get("future_outcome") or {}).get("classification", "UNKNOWN")
        cls[c] = cls.get(c, 0) + 1

    def mean(xs):
        return round(statistics.fmean(xs), 3) if xs else None

    def med(xs):
        return round(statistics.median(xs), 3) if xs else None

    false_accept = [r for r in acc
                    if (r.get("future_outcome") or {}).get("classification") in BAD_CLASSES
                    or float((r.get("future_outcome") or {}).get("alpha") or 0) < 0]
    false_reject = [r for r in rej if float((r.get("future_outcome") or {}).get("alpha") or 0) > 0]

    n = len(rows)
    return {
        "n": n,
        "measurable": len(measurable),
        "unknown_share": round(len(unmeasurable) / n, 3) if n else None,
        "classification_mix": cls,
        "forecast_bias": {
            "mean_alpha": mean(alphas), "median_alpha": med(alphas),
            "positive": sum(1 for a in alphas if a > 0), "negative": sum(1 for a in alphas if a < 0),
        },
        "accepted": {"n": len(acc), "mean_alpha": mean([float((r["future_outcome"])["alpha"]) for r in acc])},
        "rejected": {"n": len(rej), "mean_alpha": mean([float((r["future_outcome"])["alpha"]) for r in rej])},
        "benchmark_alpha_by_construction": 0.0,      # alpha is already benchmark-relative
        "false_acceptance": len(false_accept),
        "false_rejection": len(false_reject),
        "counterfactual": (f"rejected basket {mean([float((r['future_outcome'])['alpha']) for r in rej])} "
                           f"vs accepted {mean([float((r['future_outcome'])['alpha']) for r in acc])} "
                           f"vs benchmark 0.0") if measurable else "not measurable yet",
    }


def eligibility(m: dict) -> dict:
    """Report eligibility for the NEXT level. Report only — this function never promotes anything."""
    reasons = []
    if m["n"] < 3:
        reasons.append(f"cohort n={m['n']} < 3 (PROVISIONAL threshold)")
    if m["measurable"] < m["n"]:
        reasons.append(f"{m['n'] - m['measurable']} record(s) not yet measurable")
    if m["forecast_bias"]["positive"] == 0 or m["forecast_bias"]["negative"] == 0:
        reasons.append("cohort has no mixed win/loss outcome")
    return {"eligible_for_policy_evidence": not reasons, "blockers": reasons,
            "note": "eligibility is not a promotion; the gate also needs out-of-sample + rollback"}


def learning_speed(names: int, hold_months: float, target_n: int = 3) -> dict:
    """How fast a book at this horizon can produce a cohort [s11-13].

    A long-horizon book learns from FEWER independent observations per year, so a learning gate that
    needs n>=3 is paid for in either time or breadth. This turns that trade-off into a number instead
    of an argument: hold_months is the average holding period, names the number of concurrent
    positions (breadth is what buys back the learning speed that a long horizon spends).

    Returns observations/year and the time to reach `target_n` outcomes, in months.
    """
    if names <= 0 or hold_months <= 0:
        return {"names": names, "hold_months": hold_months, "observations_per_year": 0.0,
                "months_to_cohort_n3": None,
                "note": "names and hold_months must be positive"}
    per_year = names * (12.0 / hold_months)
    months_to_target = (target_n / per_year) * 12.0
    return {
        "names": names,
        "hold_months": hold_months,
        "observations_per_year": round(per_year, 1),
        "months_to_cohort_n3": round(months_to_target, 1),
        "note": (f"{names} concurrent name(s) at a {hold_months:g}-month horizon produce "
                 f"{per_year:.1f} measurable outcome(s)/year -> n={target_n} in "
                 f"~{months_to_target:.1f} months. Breadth, not time, buys back learning speed."),
    }


def compute(store: ArchStore) -> dict:
    """Group the cohort layer by class-level key and compute metrics per group."""
    rows = store.current("cohort")
    groups: dict = {}
    for r in rows:
        groups.setdefault(key_of(r), []).append(r)
    out = {}
    for k, rs in sorted(groups.items(), key=lambda kv: str(kv[0])):
        m = metrics(rs)
        m["eligibility"] = eligibility(m)
        m["learning_level"] = learning_level(m)
        out["|".join(k)] = m
    refused = [k for k in out if k == "TICKER_SCOPED_REFUSED"]
    return {"cohorts": out,
            "summary": {"records": len(rows), "cohorts": len(out),
                        "ticker_scoped_refused": len(refused),
                        "note": "no record may be grouped by ticker [s12]"}}


def learning_level(m: dict) -> str:
    """Derive the current learning level of a cohort. Never above POLICY_EVIDENCE automatically."""
    if m["measurable"] == 0:
        return "OBSERVATION"
    if m["n"] < 3:
        return "OBSERVATION"
    if not m["eligibility"]["eligible_for_policy_evidence"]:
        return "PATTERN"
    return "POLICY_EVIDENCE"
