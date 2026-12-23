"""
Hype over time for one product.

monthly      share of opinions that are positive, for each month with enough comments
moving avg   3-month moving average (smooths out one-off viral months)
forecast     Holt's trend-adjusted exponential smoothing (alpha 0.4, beta 0.3), one month ahead
runs test    Wald–Wolfowitz runs test on months above/below the median: is the up and down
             pattern random, or is there a real streak (sustained hype or a slump)?
"""
import math

import pandas as pd

MIN_MONTH = 15  # months with fewer comments than this are too noisy to plot
ALPHA, BETA = 0.4, 0.3


def _hype(g):
    op = g[g["sentiment"].isin(["Positive", "Negative", "Mixed"])]
    return 100 * (op["sentiment"] == "Positive").mean() if len(op) else None


def holt(values, alpha=ALPHA, beta=BETA):
    level, trend = values[0], (values[1] - values[0]) if len(values) > 1 else 0.0
    fitted = [values[0]]
    for v in values[1:]:
        prev_level = level
        level = alpha * v + (1 - alpha) * (level + trend)
        trend = beta * (level - prev_level) + (1 - beta) * trend
        fitted.append(level)
    return level + trend, trend, fitted


def runs_test(values):
    med = sorted(values)[len(values) // 2]
    signs = [v > med for v in values if v != med]
    n1, n2 = sum(signs), len(signs) - sum(signs)
    if n1 == 0 or n2 == 0 or len(signs) < 6:
        return None
    runs = 1 + sum(1 for a, b in zip(signs, signs[1:]) if a != b)
    mu = 2 * n1 * n2 / (n1 + n2) + 1
    var = (2 * n1 * n2 * (2 * n1 * n2 - n1 - n2)) / (((n1 + n2) ** 2) * (n1 + n2 - 1))
    z = (runs - mu) / math.sqrt(var) if var > 0 else 0.0
    return {"runs": runs, "expected": round(mu, 2), "z": round(z, 2), "random": bool(abs(z) < 1.96)}


def series(df):
    d = df.dropna(subset=["published_at"]).copy()
    if d.empty:
        return None
    d["month"] = d["published_at"].dt.tz_convert(None).dt.to_period("M")
    months = []
    for m, g in d.groupby("month"):
        h = _hype(g)
        if len(g) >= MIN_MONTH and h is not None:
            months.append({"month": str(m), "comments": int(len(g)), "hype": round(h, 1)})
    if len(months) < 4:
        return {"months": months, "enough": False}
    vals = [m["hype"] for m in months]
    ma = pd.Series(vals).rolling(3).mean()
    for m, v in zip(months, ma):
        m["ma3"] = None if pd.isna(v) else round(float(v), 1)
    nxt, trend, fitted = holt(vals)
    last = pd.Period(months[-1]["month"], "M") + 1
    direction = "rising" if trend > 1 else "falling" if trend < -1 else "steady"
    return {"months": months, "enough": True,
            "forecast": {"month": str(last), "hype": round(max(0, min(100, nxt)), 1), "trend_per_month": round(trend, 2)},
            "direction": direction, "runs_test": runs_test(vals)}
