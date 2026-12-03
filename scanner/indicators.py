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


def cross_snapshot(monthly, today, level=60, min_below=18):
    """Closed monthly RSI crossed up through `level` after at least `min_below` candles below it."""
    m = monthly.dropna(subset=["Close"])
    cur = pd.Period(pd.Timestamp(today), "M")
    if not month_is_closed(pd.Timestamp(today)) and len(m) and pd.Period(m.index[-1], "M") == cur:
        m = m.iloc[:-1]
    if len(m) < 24:
        return None
    r = rsi(m["Close"].values)
    n = len(r) - 1
    if np.isnan(r[n]) or r[n] < level or np.isnan(r[n - 1]) or r[n - 1] >= level:
        return None
    below = 0
    for k in range(1, n - 13):
        if np.isnan(r[n - k]) or r[n - k] >= level:
            break
        below += 1
    if below < min_below:
        return None
    return {"candle": str(m.index[n].date())[:7], "rsi": round(float(r[n]), 1), "prev_rsi": round(float(r[n - 1]), 1), "candles_below": below}


def _pivot_lows(low, k):
    out = []
    for i in range(k, len(low) - k):
        w = low[i - k:i + k + 1]
        if low[i] == w.min() and (w == low[i]).sum() == 1:
            out.append(i)
    return out


def support_zones(daily, today, cfg):
    """Nearest support under the price on the daily and weekly chart: swing lows and moving averages."""
    d = daily.dropna(subset=["Close"])
    px = float(d["Close"].iloc[-1])
    near = cfg["near_pct"]

    def nearest(close, low, mas, k, lookback):
        cands = []
        lw = np.asarray(low[-lookback:], dtype=float)
        for i in _pivot_lows(lw, k):
            cands.append((f"swing low {lw[i]:.1f}", float(lw[i])))
        for n_, lab in mas:
            if len(close) >= n_:
                cands.append((f"{lab} {close[-n_:].mean():.1f}", float(close[-n_:].mean())))
        best = None
        for lab, lv in cands:
            dist = (px / lv - 1) * 100
            if -1.0 <= dist <= near and (best is None or abs(dist) < abs(best[2])):
                best = (lab, lv, dist)
        return best

    dc, dl = d["Close"].values, (d["Low"] if "Low" in d else d["Close"]).values
    bd = nearest(dc, dl, [(20, "20-day avg"), (50, "50-day avg"), (100, "100-day avg"), (200, "200-day avg")], cfg["daily_pivot_k"], 150)
    w = d.resample("W-FRI").agg({"Close": "last", "Low": "min"}).dropna() if "Low" in d else d["Close"].resample("W-FRI").last().dropna().to_frame()
    wc = w["Close"].values
    wl = (w["Low"] if "Low" in w else w["Close"]).values
    bw = nearest(wc, wl, [(10, "10-week avg"), (20, "20-week avg"), (40, "40-week avg")], cfg["weekly_pivot_k"], 104)
    fmt = lambda b: None if b is None else f"{b[0]} ({b[2]:+.1f}% from price)"
    return {"daily_support": fmt(bd), "weekly_support": fmt(bw), "at_daily_support": bd is not None, "at_weekly_support": bw is not None}


def fundamental_verdict(f, rules):
    """Major long-term checks only. Returns passed, available, detail, red_flags, verdict."""
    spec = [
        ("ROCE %", f.get("roce"), lambda v: v >= rules["roce_min"], f">= {rules['roce_min']}"),
        ("Sales growth (CAGR) %", f.get("sales_cagr"), lambda v: v >= rules["sales_cagr_min"], f">= {rules['sales_cagr_min']}"),
        ("Profit growth (CAGR) %", f.get("profit_cagr"), lambda v: v >= rules["profit_cagr_min"], f">= {rules['profit_cagr_min']}"),
        ("Debt / Equity", f.get("de"), lambda v: v <= rules["de_max"], f"<= {rules['de_max']}"),
        ("Cash flow vs profit", f.get("cash_quality"), lambda v: v >= rules["cash_quality_min"], f">= {rules['cash_quality_min']}"),
        ("Promoter holding %", f.get("promoter"), lambda v: v >= rules["promoter_min"], f">= {rules['promoter_min']}"),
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
    rf = rules["red_flags"]
    flags = []
    if f.get("de") is not None and f["de"] > rf["de_above"]:
        flags.append(f"High debt (D/E {f['de']})")
    if f.get("cash_quality") is not None and f["cash_quality"] < rf["cash_quality_below"]:
        flags.append("Cash flow far below profit")
    if f.get("profit_cagr") is not None and f["profit_cagr"] < rf["profit_cagr_below"]:
        flags.append("Profit shrinking")
    if f.get("promoter") is not None and f["promoter"] < rf["promoter_below"]:
        flags.append("Low promoter holding")
    if avail < 4:
        verdict = "Not enough data"
    elif flags:
        verdict = "Weak (red flag)"
    elif passed >= rules["strong_at"]:
        verdict = "Strong"
    elif passed >= rules["good_at"]:
        verdict = "Good"
    else:
        verdict = "Weak"
    return passed, avail, detail, flags, verdict


def delivery_verdict(ratio, cfg):
    if ratio is None:
        return "No delivery data"
    return "Rising delivery" if ratio >= cfg["rising_at"] else "Falling delivery" if ratio < cfg["falling_below"] else "Flat delivery"


def sector_verdict(t):
    """t: sector trend dict. Supportive when the sector index is above its 200-day average and beating the market over 3 months."""
    if not t or t.get("above_200dma") is None:
        return "Unknown"
    pts = sum([bool(t.get("above_200dma")), bool(t.get("above_50dma")), (t.get("rs_3m") or 0) > 0, (t.get("rsi_w") or 0) > 50])
    return "Supportive" if pts >= 3 else "Neutral" if pts == 2 else "Weak"


def final_verdict(fund_verdict, sector, news_risk):
    if fund_verdict in ("Strong", "Good") and sector != "Weak" and not news_risk:
        return "Strong candidate" if fund_verdict == "Strong" and sector == "Supportive" else "Candidate"
    if fund_verdict.startswith("Weak"):
        return "Avoid for long term (momentum only)"
    return "Watch: check news and data" if news_risk or fund_verdict == "Not enough data" else "Watch"


def evaluate_strategy(strat, tech, brk, cross):
    """Technical rules only (delivery, sector and fundamentals are information). Returns (passes, reason)."""
    t = strat["technical"]
    if "rsi" in t:
        if tech is None:
            return False, "not enough history"
        for frame, (lo, hi) in t["rsi"].items():
            v = tech.get("rsi_" + frame)
            if v is None or not lo <= v <= hi:
                return False, f"{frame} RSI {v} outside {lo}-{hi}"
    if "breakout" in t and brk is None:
        return False, "no multi-year breakout"
    if "cross" in t and cross is None:
        return False, "no RSI cross"
    return True, "technical rules met"
