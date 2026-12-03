"""Pure indicator and strategy functions. No network access here, so they can be tested offline."""
import numpy as np
import pandas as pd


def rsi(close, n=14):
    c = np.asarray(close, dtype=float)
    out = np.full(len(c), np.nan)
    if len(c) <= n:
        return out
    d = np.diff(c)
    g = np.where(d > 0, d, 0.0)
    l = np.where(d < 0, -d, 0.0)
    ag, al = g[:n].mean(), l[:n].mean()
    out[n] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(n, len(d)):
        ag = (ag * (n - 1) + g[i]) / n
        al = (al * (n - 1) + l[i]) / n
        out[i + 1] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def last_rsi(close):
    r = rsi(close)
    return None if len(r) == 0 or np.isnan(r[-1]) else round(float(r[-1]), 1)


def month_is_closed(today):
    """True if `today` is the last trading weekday of its month (so the month's candle is complete)."""
    nxt = today + pd.Timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += pd.Timedelta(days=1)
    return nxt.month != today.month


def tech_snapshot(daily, monthly, today):
    """daily: DataFrame[Close, Volume] indexed by date. monthly: DataFrame[High, Close, Volume] indexed by month-start date.
    Returns the numbers every strategy needs, using CLOSED monthly and weekly candles only."""
    d = daily.dropna(subset=["Close"])
    m = monthly.dropna(subset=["Close", "High"])
    if len(d) < 120 or len(m) < 24:
        return None
    today = pd.Timestamp(today)
    # weekly closes (Friday), drop an unfinished week
    w = d["Close"].resample("W-FRI").last().dropna()
    if d.index[-1].weekday() < 4 and w.index[-1] > d.index[-1]:
        w = w.iloc[:-1]
    # monthly: drop the running month
    mm = m.copy()
    cur = pd.Period(today, "M")
    if not month_is_closed(today) and pd.Period(mm.index[-1], "M") == cur:
        mm = mm.iloc[:-1]
    q = mm["Close"][mm.index.month.isin([3, 6, 9, 12])]
    close = d["Close"].values
    snap = {
        "price": round(float(close[-1]), 2),
        "rsi_D": last_rsi(close), "rsi_W": last_rsi(w.values),
        "rsi_M": last_rsi(mm["Close"].values), "rsi_Q": last_rsi(q.values) if len(q) > 15 else None,
        "hi52": round(float(close[-252:].max()), 2),
    }
    snap["dist_52w_pct"] = round((1 - close[-1] / snap["hi52"]) * 100, 1)
    return snap


def breakout_snapshot(daily, monthly, today, min_years=3, fresh_sessions=5):
    """Closing breakout above the highest monthly high of the last `min_years` full years, on a 52-week closing high."""
    d = daily.dropna(subset=["Close"])
    m = monthly.dropna(subset=["Close", "High"])
    if len(d) < 260 or len(m) < min_years * 12 + 6:
        return None
    cur = pd.Period(pd.Timestamp(today), "M")
    prior = m[[pd.Period(x, "M") < cur for x in m.index]]
    if len(prior) < min_years * 12:
        return None
    win = prior.iloc[-min_years * 12:]
    level = float(win["High"].max())
    close = d["Close"].values
    n = len(close) - 1
    if not close[n] > level:
        return None
    bj = None
    for j in range(max(1, n - fresh_sessions + 1), n + 1):
        if close[j] > level and close[j] >= close[max(0, j - 251):j].max():
            bj = j
            break
    if bj is None:
        return None
    above = prior[prior["High"] >= close[n]]
    if len(above):
        age_m = (cur - pd.Period(above.index[-1], "M")).n
        ath = False
    else:
        age_m = (cur - pd.Period(prior["High"].idxmax(), "M")).n
        ath = True
    if age_m < min_years * 12:
        return None
    vol = d["Volume"].fillna(0).values
    base = vol[max(0, bj - 20):bj]
    vr = float(vol[bj] / base.mean()) if len(base) and base.mean() > 0 else None
    return {"level": round(level, 2), "breakout_date": str(d.index[bj].date()), "age_years": round(age_m / 12, 1),
            "all_time_high": ath, "volume_ratio": None if vr is None else round(vr, 2)}


def delivery_ratio(series):
    """series: list of delivery quantities, oldest first. Mean of last 5 sessions vs the up-to-20 before them."""
    s = [x for x in series if x is not None]
    if len(s) < 10:
        return None
    last5, prior = s[-5:], s[-25:-5]
    pm = sum(prior) / len(prior)
    return None if pm == 0 else round(sum(last5) / 5 / pm, 2)


def fundamental_checks(f, rules):
    """f: dict of fundamental numbers (None when unavailable). Returns (passed, available, detail list)."""
    spec = [
        ("ROCE %", f.get("roce"), lambda v: v >= rules["roce_min"], f">= {rules['roce_min']}"),
        ("ROE %", f.get("roe"), lambda v: v >= rules["roe_min"], f">= {rules['roe_min']}"),
        ("Debt/Equity", f.get("de"), lambda v: v <= rules["de_max"], f"<= {rules['de_max']}"),
        ("Interest cover x", f.get("icr"), lambda v: v >= rules["icr_min"], f">= {rules['icr_min']}"),
        ("Sales CAGR %", f.get("sales_cagr"), lambda v: v >= rules["sales_cagr_min"], f">= {rules['sales_cagr_min']}"),
        ("Profit CAGR %", f.get("profit_cagr"), lambda v: v >= rules["profit_cagr_min"], f">= {rules['profit_cagr_min']}"),
        ("Promoter %", f.get("promoter"), lambda v: v >= rules["promoter_min"], f">= {rules['promoter_min']}"),
        ("Cash quality (OCF/profit)", f.get("cash_quality"), lambda v: v >= rules["cash_quality_min"], f">= {rules['cash_quality_min']}"),
    ]
    detail, passed, avail = [], 0, 0
    for name, val, test, rule in spec:
        if val is None or (isinstance(val, float) and np.isnan(val)):
            detail.append({"check": name, "value": None, "rule": rule, "result": "n/a"})
            continue
        avail += 1
        ok = bool(test(val))
        passed += ok
        detail.append({"check": name, "value": round(float(val), 2), "rule": rule, "result": "pass" if ok else "fail"})
    return passed, avail, detail


def grade(passed, avail, min_checks):
    if avail < 4:
        return "Insufficient data"
    return "Strong" if passed >= min_checks + 1 else "Good" if passed >= min_checks else "Weak"


def evaluate_strategy(strat, tech, brk, vol_ratio, deliv_ratio):
    """Returns (passes, reasons). tech/brk may be None."""
    t = strat["technical"]
    if "rsi" in t:
        if tech is None:
            return False, ["not enough history"]
        for frame, (lo, hi) in t["rsi"].items():
            v = tech.get("rsi_" + frame)
            if v is None or not lo <= v <= hi:
                return False, [f"{frame} RSI {v} outside {lo}-{hi}"]
    if "breakout" in t:
        if brk is None:
            return False, ["no multi-year breakout"]
    if "volume_or_delivery" in t:
        c = t["volume_or_delivery"]
        okv = vol_ratio is not None and vol_ratio >= c["min_volume_ratio"]
        okd = deliv_ratio is not None and deliv_ratio >= c["min_delivery_ratio"]
        if not (okv or okd):
            return False, ["volume and delivery both weak"]
    return True, ["all technical rules met"]
