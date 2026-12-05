#!/usr/bin/env python3
# cql-regression: gs-futu-risk-analysis H1
"""fixture: gs-futu-risk-analysis -- the risk maths and the policy s8B position rule.

Every value asserted here is hand-computable from a synthetic series, so the fixture checks the
FORMULAS, not a snapshot of live data (policy s8B: every figure must be recomputable).

TEETH: run with GS_RISK_DIR pointing at a copy whose volatility is NOT annualised and this
fixture must FAIL.
"""
import math
import os
import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, os.environ.get("GS_RISK_DIR") or str(_HERE.parents[2] / "scripts"))
import gs_risk as R

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  :: " + str(detail)))
    if not cond:
        FAILS.append(name)


def from_returns(rets, start=100.0):
    """Build a close series whose LOG returns are exactly `rets`."""
    out, c = [start], start
    for r in rets:
        c *= math.exp(r)
        out.append(c)
    return out


def main():
    # 1. returns
    lr = R.log_returns([100.0, 110.0, 121.0])
    check("log_returns is log-based", all(abs(x - math.log(1.1)) < 1e-12 for x in lr), lr)

    # 2. volatility: annualised, and zero for a flat series
    check("vol of a flat series is 0", R.realised_vol([100.0] * 10) == 0.0, R.realised_vol([100.0] * 10))
    vol = R.realised_vol(from_returns([0.01, -0.01, 0.01, -0.01]))
    check("vol is ANNUALISED (stdev x sqrt(252))", abs(vol - 0.1833) < 0.0005, round(vol, 6))
    check("vol needs at least two returns", R.realised_vol([100.0]) is None, R.realised_vol([100.0]))

    # 3. drawdown: 100 -> 50 is -50%; a monotone rise is 0
    check("max drawdown of 100->50->75 is -50%", abs(R.max_drawdown([100.0, 50.0, 75.0]) + 0.5) < 1e-12,
          R.max_drawdown([100.0, 50.0, 75.0]))
    check("max drawdown of a rising series is 0", R.max_drawdown([100.0, 110.0, 120.0]) == 0.0)

    # 4. downside deviation ignores gains
    check("downside deviation of an all-gain series is 0",
          R.downside_deviation(from_returns([0.01, 0.02, 0.03])) == 0.0)
    check("downside deviation counts only the falls",
          R.downside_deviation(from_returns([-0.02, 0.05, -0.03])) > 0)

    # 5. beta / correlation
    rets = [0.01, 0.02, -0.01, 0.015]
    b, c = R.beta_corr(from_returns(rets), from_returns(rets))
    check("beta against itself is 1.0 and corr is 1.0",
          abs(b - 1.0) < 1e-9 and abs(c - 1.0) < 1e-9, (b, c))
    b2, _ = R.beta_corr(from_returns([2 * x for x in rets]), from_returns(rets))
    check("a 2x basket has beta 2.0", abs(b2 - 2.0) < 1e-9, b2)

    # 6. liquidity
    check("liquidity is the mean turnover", R.liquidity([1e6, 3e6]) == 2e6, R.liquidity([1e6, 3e6]))
    check("liquidity of nothing is None", R.liquidity([]) is None)

    # 7. the s8B rule: the position's own volatility may move R of the book
    s = R.size_from_risk(500_000.0, 0.005, 10.0, 0.25, 100)
    check("s8B size: 2,500 risk budget / (10 x 0.25) = 1,000 shares", s["qty"] == 1000.0, s)
    check("s8B size reports the constraint that bound", s["binding"] == "volatility target", s["binding"])
    check("s8B cost is qty x price", s["cost"] == 10_000.0, s["cost"])
    check("s8B says when a policy cap bound instead",
          R.size_from_risk(500_000.0, 0.005, 10.0, 0.25, 100, cap_qty=500.0)["binding"] == "policy cap",
          R.size_from_risk(500_000.0, 0.005, 10.0, 0.25, 100, cap_qty=500.0))
    check("s8B REFUSES with no volatility (never guess a size)",
          R.size_from_risk(500_000.0, 0.005, 10.0, None, 100)["qty"] == 0.0)
    check("s8B REFUSES when one lot already exceeds the budget",
          R.size_from_risk(500_000.0, 0.005, 10.0, 5.0, 100)["qty"] == 0.0,
          R.size_from_risk(500_000.0, 0.005, 10.0, 5.0, 100))
    check("s8B refuses bad inputs",
          R.size_from_risk(0.0, 0.005, 10.0, 0.25, 100)["qty"] == 0.0)
    check("TEETH: a bigger R buys more (the parameter is live)",
          R.size_from_risk(500_000.0, 0.010, 10.0, 0.25, 100)["qty"] == 2000.0,
          R.size_from_risk(500_000.0, 0.010, 10.0, 0.25, 100)["qty"])

    # 8. the sheet keeps predictions OUT and marks what is measured
    sheet = R.risk_sheet(from_returns(rets), from_returns(rets), [1e6, 2e6])
    check("risk_sheet reports the measured figures only",
          set(sheet) == {"points", "last", "vol_annual", "max_drawdown", "downside_dev",
                         "beta", "corr", "liquidity"}, sorted(sheet))

    print("\n%s" % ("ALL PASS" if not FAILS else "FAILED: " + ", ".join(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
