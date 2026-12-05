#!/usr/bin/env python
"""Risk / return analytics on FACTS (policy s8B).

Measures, recomputed from klines -- never asserted:
  realised volatility, max drawdown, downside deviation, beta + correlation vs the book's
  benchmark, liquidity, position risk contribution, and the volatility-derived position size.

What does NOT live here: predictions. They belong to the prediction layer (policy s3C) and are
never consumable as evidence; this module only answers "what DID happen / how risky is it".

The maths is pure (functions take price series), so a fixture drives it without a broker; only
`load_series` talks to the API, and `size_from_risk` is the s8B position rule:

    qty = floor( (book_equity * R) / (price * vol) / lot ) * lot

i.e. the position's own volatility is allowed to move R of the book (R = the Commander's
number; every cap from s3 still applies on top as a ceiling).
"""
from __future__ import annotations

import argparse
import itertools
import math
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HOME / "scripts"))

JST = timezone(timedelta(hours=9))
TRADING_PY = HOME / "venvs/trading/Scripts/python.exe"
BENCHMARK = {"HK": "HK.02800", "US": "US.SPY"}
DEFAULT_R = 0.005          # policy s8B: risk per position = 0.5% of the book (Commander's number)


# ---------------------------------------------------------------- pure maths
def log_returns(closes):
    """Daily log returns from a close series, oldest first."""
    return [math.log(b / a) for a, b in itertools.pairwise(closes) if a > 0 and b > 0]


def realised_vol(closes, periods=252):
    """Annualised stdev of daily log returns. Needs >= 2 closes; else None."""
    r = log_returns(closes)
    if len(r) < 2:
        return None
    return statistics.stdev(r) * math.sqrt(periods)


def max_drawdown(closes):
    """Largest peak-to-trough fall as a negative fraction (0.0 if it never fell)."""
    peak, worst = None, 0.0
    for c in closes:
        peak = c if peak is None or c > peak else peak
        if peak:
            worst = min(worst, c / peak - 1.0)
    return worst


def downside_deviation(closes, periods=252):
    """Annualised stdev of the NEGATIVE returns only (0.0 if there are none)."""
    neg = [x for x in log_returns(closes) if x < 0]
    if len(neg) < 2:
        return 0.0
    return statistics.stdev(neg) * math.sqrt(periods)


def beta_corr(asset_closes, bench_closes):
    """(beta, correlation) of the asset's returns against the benchmark's, paired by index."""
    a, b = log_returns(asset_closes), log_returns(bench_closes)
    n = min(len(a), len(b))
    a, b = a[-n:], b[-n:]
    if n < 2:
        return None, None
    var_b = statistics.variance(b)
    if var_b == 0:
        return None, None
    beta = statistics.covariance(a, b) / var_b
    corr = statistics.correlation(a, b) if statistics.pstdev(a) > 0 else None
    return beta, corr


def liquidity(turnovers):
    """Mean daily turnover (the currency value traded) over the window, or None."""
    vals = [float(t) for t in turnovers if t]
    return sum(vals) / len(vals) if vals else None


def size_from_risk(book_equity: float, risk_pct: float, price: float, vol, lot: int,
                   cap_qty: float | None = None) -> dict:
    """Policy s8B: size so the position's own volatility can move `risk_pct` of the book.

    Returns the quantity plus every input it used, so the caller can PRINT which constraint
    bound -- silently swapping a number is what this rule exists to prevent.
    """
    out = {"qty": 0.0, "cost": 0.0, "risk_budget": book_equity * risk_pct,
           "per_share_risk": None, "binding": "", "vol": vol, "risk_pct": risk_pct}
    if not (book_equity > 0 and 0 < risk_pct < 1 and price > 0 and lot > 0):
        out["binding"] = "bad inputs"
        return out
    if not vol or vol <= 0:
        out["binding"] = "no volatility measure -> refuse (never guess a size)"
        return out
    per_share = price * vol
    out["per_share_risk"] = per_share
    qty = math.floor((out["risk_budget"] / per_share) / lot) * lot
    out["binding"] = "volatility target"
    if cap_qty is not None and qty > cap_qty:
        qty, out["binding"] = cap_qty, "policy cap"
    if qty <= 0:
        out["binding"] = "one lot already exceeds the risk budget -> refuse"
        return out
    out["qty"] = float(qty)
    out["cost"] = float(qty) * price
    return out


def risk_sheet(closes, bench_closes=None, turnovers=None) -> dict:
    """Every measured figure for one name, in one dict."""
    sheet = {
        "points": len(closes),
        "last": closes[-1] if closes else None,
        "vol_annual": realised_vol(closes),
        "max_drawdown": max_drawdown(closes) if closes else None,
        "downside_dev": downside_deviation(closes),
        "beta": None, "corr": None, "liquidity": liquidity(turnovers or []),
    }
    if bench_closes:
        sheet["beta"], sheet["corr"] = beta_corr(closes, bench_closes)
    return sheet


# ---------------------------------------------------------------- API loader
def load_series(market: str, code: str, days: int = 120) -> dict:
    """Daily closes (and turnovers) for `code` and the book's benchmark, from the broker."""
    from futu import AuType, KLType, OpenQuoteContext
    end = datetime.now(JST).strftime("%Y-%m-%d")
    start = (datetime.now(JST) - timedelta(days=days * 2)).strftime("%Y-%m-%d")
    ctx = OpenQuoteContext(host="127.0.0.1", port=11111)
    try:
        def klines(c):
            ret, d, _pk = ctx.request_history_kline(c, start=start, end=end, ktype=KLType.K_DAY,
                                                    autype=AuType.QFQ, max_count=days)
            if ret != 0:
                raise RuntimeError(f"kline failed for {c}: {d}")
            recs = d.to_dict("records")
            return [float(r["close"]) for r in recs], [float(r.get("turnover") or 0) for r in recs]

        closes, turnovers = klines(code)
        bench_code = BENCHMARK.get(market, BENCHMARK["HK"])
        try:
            bench, _ = klines(bench_code)
        except RuntimeError as e:
            print(f"  (benchmark {bench_code} unavailable: {e})", file=sys.stderr)
            bench = []
        return {"code": code, "benchmark": bench_code, "closes": closes,
                "turnovers": turnovers, "bench_closes": bench}
    finally:
        ctx.close()


def vol_for(market: str, code: str, days: int = 120) -> dict:
    """Measured inputs the s8B sizing needs: {vol, last, benchmark, points}. vol may be None.

    A caller that gets vol=None must REFUSE to size (policy s8B: never guess a size), so this
    returns the failure instead of raising: the decision belongs to the caller.
    """
    s = load_series(market, code, days)
    return {"vol": realised_vol(s["closes"]), "last": s["closes"][-1] if s["closes"] else None,
            "benchmark": s["benchmark"], "points": len(s["closes"])}


def main() -> int:
    ap = argparse.ArgumentParser(description="Risk sheet + s8B volatility-derived size (facts only)")
    ap.add_argument("--market", default="HK", choices=["HK", "US"])
    ap.add_argument("--code", required=True)
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--book-equity", type=float, default=500_000.0,
                    help="the BOOK's equity (policy s8 splits each market in two books)")
    ap.add_argument("--risk-pct", type=float, default=DEFAULT_R,
                    help="R: risk per position as a fraction of the book (Commander's number)")
    ap.add_argument("--lot", type=int, default=0, help="board lot (0 = look it up)")
    ap.add_argument("--price", type=float, default=0.0, help="entry price (0 = last close)")
    a = ap.parse_args()

    s = load_series(a.market, a.code, a.days)
    sheet = risk_sheet(s["closes"], s["bench_closes"], s["turnovers"])
    lot, price = a.lot, a.price
    if not lot or not price:
        import futu_trade as trade
        ctxq = trade.open_quote_ctx()
        try:
            last, lot_q, _ind = trade.market_info(ctxq, a.market, a.code)
        finally:
            ctxq.close()
        lot = lot or lot_q
        price = price or last
    size = size_from_risk(a.book_equity, a.risk_pct, price, sheet["vol_annual"], lot)

    print(f"{a.market} {a.code}  benchmark={s['benchmark']}  points={sheet['points']}  last={sheet['last']}")
    print(f"  realised vol (annualised) : {sheet['vol_annual']:.2%}" if sheet["vol_annual"] else "  vol: n/a")
    print(f"  max drawdown              : {sheet['max_drawdown']:.2%}")
    print(f"  downside deviation        : {sheet['downside_dev']:.2%}")
    print(f"  beta / corr vs benchmark  : {sheet['beta'] if sheet['beta'] is None else round(sheet['beta'], 3)}"
          f" / {sheet['corr'] if sheet['corr'] is None else round(sheet['corr'], 3)}")
    print(f"  mean daily turnover       : {sheet['liquidity']:,.0f}" if sheet["liquidity"] else "  liquidity: n/a")
    print(f"  s8B size @ R={a.risk_pct:.2%} of {a.book_equity:,.0f}: qty={size['qty']:,.0f} "
          f"cost={size['cost']:,.0f} ({size['cost'] / a.book_equity:.2%} of the book) "
          f"binding={size['binding']} lot={lot}")
    print(f"  per-share risk (price x vol) = {size['per_share_risk'] if size['per_share_risk'] else 'n/a'}")
    print("  FACTS ONLY -- any prediction lives on the prediction layer and is NEVER evidence (s3C)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
