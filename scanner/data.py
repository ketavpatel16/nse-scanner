"""All network access: universe, prices, fundamentals, NSE delivery data, economy numbers."""
import io, time, datetime as dt
import numpy as np, pandas as pd, requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept": "text/csv,application/json,*/*", "Accept-Language": "en-US,en;q=0.9"}


def get_universe():
    """NSE equity list; falls back to Nifty index lists, then to a committed snapshot."""
    tries = [("https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv", "SYMBOL", True),
             ("https://archives.nseindia.com/content/equities/EQUITY_L.csv", "SYMBOL", True)]
    for url, col, eq in tries:
        try:
            r = requests.get(url, headers=UA, timeout=30)
            r.raise_for_status()
            df = pd.read_csv(io.StringIO(r.text))
            df.columns = [c.strip() for c in df.columns]
            df = df[df["SERIES"].str.strip() == "EQ"]
            return dict(zip(df["SYMBOL"].str.strip(), df["NAME OF COMPANY"].str.strip())), "NSE EQUITY_L.csv"
        except Exception as e:
            print("universe source failed:", url, e)
    names = {}
    for fn in ["ind_nifty500list.csv", "ind_niftymicrocap250_list.csv", "ind_niftysmallcap250_list.csv"]:
        try:
            r = requests.get("https://www.niftyindices.com/IndexConstituent/" + fn, headers=UA, timeout=30)
            r.raise_for_status()
            df = pd.read_csv(io.StringIO(r.text))
            names.update(dict(zip(df["Symbol"].str.strip(), df["Company Name"].str.strip())))
        except Exception as e:
            print("fallback list failed:", fn, e)
    if names:
        return names, "Nifty index lists (fallback)"
    try:
        df = pd.read_csv("config/universe.csv")
        return dict(zip(df["symbol"], df["symbol"])), "config/universe.csv"
    except Exception:
        raise SystemExit("Could not get a list of NSE stocks from any source.")


def _split(frames, t):
    for df in frames:
        if isinstance(df.columns, pd.MultiIndex) and t in df.columns.get_level_values(0):
            x = df[t].dropna(how="all")
            if len(x):
                return x
    return None


def download(tickers, period, interval, batch=100):
    import yfinance as yf
    frames = []
    for i in range(0, len(tickers), batch):
        b = tickers[i:i + batch]
        for attempt in range(4):
            try:
                df = yf.download(b, period=period, interval=interval, group_by="ticker", auto_adjust=False,
                                 progress=False, threads=True)
                if isinstance(df.columns, pd.MultiIndex) and len(df):
                    frames.append(df)
                    break
            except Exception as e:
                print("download retry", interval, i, e)
            time.sleep(5 * (attempt + 1))
        print(f"{interval}: {min(i + batch, len(tickers))}/{len(tickers)}", flush=True)
    return frames


split = _split


def _row(df, names):
    for n in names:
        if n in df.index:
            return df.loc[n].dropna()
    return pd.Series(dtype=float)


def _hist(inc, bs, cf):
    """Yearly series (oldest to latest, up to 5 years) for the A to Z Health ratios. Missing values stay None."""
    def yr(df, names):
        r = _row(df, names)
        return {d.year: float(v) for d, v in r.items()} if len(r) else {}
    sal = yr(inc, ["Total Revenue", "Operating Revenue"])
    years = sorted(sal)[-5:]
    cogs = yr(inc, ["Cost Of Revenue"])
    ser = dict(
        sales=sal, ebitda=yr(inc, ["EBITDA", "Normalized EBITDA"]), dep=yr(cf, ["Depreciation And Amortization", "Depreciation Amortization Depletion"]) or yr(inc, ["Reconciled Depreciation"]),
        interest=yr(inc, ["Interest Expense", "Interest Expense Non Operating"]), ni=yr(inc, ["Net Income", "Net Income Common Stockholders"]),
        eps=yr(inc, ["Diluted EPS", "Basic EPS"]), equity=yr(bs, ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"]),
        debt=yr(bs, ["Total Debt"]), netblock=yr(bs, ["Net PPE", "Properties"]), cwip=yr(bs, ["Construction In Progress"]),
        assets=yr(bs, ["Total Assets"]), cur_assets=yr(bs, ["Current Assets", "Total Current Assets"]),
        cur_liab=yr(bs, ["Current Liabilities", "Total Current Liabilities"]), ocf=yr(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"]),
        capex=yr(cf, ["Capital Expenditure", "Purchase Of PPE"]))
    ar, inv, ap = yr(bs, ["Accounts Receivable", "Receivables"]), yr(bs, ["Inventory"]), yr(bs, ["Accounts Payable", "Payables"])
    out = {k: [v.get(y) for y in years] for k, v in ser.items()}
    out["capex"] = [None if x is None else abs(x) for x in out["capex"]]
    out["interest"] = [None if x is None else abs(x) for x in out["interest"]]
    base = lambda y: cogs.get(y) or sal.get(y)
    out["recv_days"] = [ar[y] / sal[y] * 365 if y in ar and sal.get(y) else None for y in years]
    out["inv_days"] = [(inv[y] / base(y) * 365 if y in inv and base(y) else (0.0 if sal.get(y) and not inv else None)) for y in years]
    out["pay_days"] = [ap[y] / base(y) * 365 if y in ap and base(y) else None for y in years]
    return out


def fundamentals(sym):
    """Numbers for the 8 fundamental checks, from Yahoo annual statements. Missing numbers stay None."""
    import yfinance as yf
    out = dict(roce=None, roe=None, de=None, icr=None, sales_cagr=None, profit_cagr=None, promoter=None, cash_quality=None,
               mcap_cr=None, sector=None, industry=None, name=None, shares=None)
    try:
        t = yf.Ticker(sym + ".NS")
        try:
            fi = t.fast_info
            if fi.get("market_cap"):
                out["mcap_cr"] = round(fi["market_cap"] / 1e7)
        except Exception:
            pass
        info = {}
        for attempt in range(4):
            try:
                info = t.info or {}
                if info.get("sector") or info.get("marketCap"):
                    break
            except Exception:
                pass
            time.sleep(2.5 * (attempt + 1))
        if out["mcap_cr"] is None and info.get("marketCap"):
            out["mcap_cr"] = round(info["marketCap"] / 1e7)
        out["sector"], out["industry"], out["name"] = info.get("sector"), info.get("industry"), info.get("shortName")
        if info.get("heldPercentInsiders") is not None:
            out["promoter"] = round(info["heldPercentInsiders"] * 100, 1)
        inc, bs, cf = t.income_stmt, t.balance_sheet, t.cashflow
        rev = _row(inc, ["Total Revenue", "Operating Revenue"]).sort_index()
        ni = _row(inc, ["Net Income", "Net Income Common Stockholders"]).sort_index()
        ebit = _row(inc, ["EBIT", "Operating Income"]).sort_index()
        intr = _row(inc, ["Interest Expense", "Interest Expense Non Operating"]).sort_index()
        ta = _row(bs, ["Total Assets"]).sort_index()
        cl = _row(bs, ["Current Liabilities", "Total Current Liabilities"]).sort_index()
        eq = _row(bs, ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"]).sort_index()
        debt = _row(bs, ["Total Debt"]).sort_index()
        ocf = _row(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"]).sort_index()
        sh = _row(bs, ["Ordinary Shares Number", "Share Issued"]).sort_index()
        out["shares"] = float(sh.iloc[-1]) if len(sh) else None
        try:
            out["hist"] = _hist(inc, bs, cf)
        except Exception as e:
            out["hist_error"] = str(e)[:60]
        if len(ebit) and len(ta) and len(cl):
            ce = ta.iloc[-1] - cl.iloc[-1]
            out["roce"] = round(float(ebit.iloc[-1] / ce * 100), 1) if ce > 0 else None
        if len(ni) and len(eq) and eq.iloc[-1] > 0:
            out["roe"] = round(float(ni.iloc[-1] / eq.iloc[-1] * 100), 1)
        if len(debt) and len(eq) and eq.iloc[-1] > 0:
            out["de"] = round(float(debt.iloc[-1] / eq.iloc[-1]), 2)
        if len(ebit) and len(intr) and abs(intr.iloc[-1]) > 0:
            out["icr"] = round(float(ebit.iloc[-1] / abs(intr.iloc[-1])), 1)
        elif len(ebit) and len(debt) and debt.iloc[-1] == 0:
            out["icr"] = 99.0
        cagr = lambda s: round(((s.iloc[-1] / s.iloc[0]) ** (1 / (len(s) - 1)) - 1) * 100, 1) if len(s) >= 3 and s.iloc[0] > 0 and s.iloc[-1] > 0 else None
        out["sales_cagr"], out["profit_cagr"] = cagr(rev), cagr(ni)
        if len(ocf) and len(ni):
            k = min(len(ocf), len(ni), 3)
            tot = float(ni.iloc[-k:].sum())
            out["cash_quality"] = round(float(ocf.iloc[-k:].sum() / tot), 2) if tot > 0 else None
    except Exception as e:
        out["error"] = str(e)[:80]
    return out


def delivery_series(symbols, today, days=45):
    """NSE sec_bhavdata_full files: delivery quantity per day for the given symbols. Returns ({sym: [qty,...]}, last_date)."""
    out = {s: [] for s in symbols}
    per = {s: [] for s in symbols}
    last = None
    d = pd.Timestamp(today) - pd.Timedelta(days=days)
    sess = requests.Session()
    sess.headers.update(UA)
    while d <= pd.Timestamp(today):
        if d.weekday() < 5:
            ds = d.strftime("%d%m%Y")
            for host in ("nsearchives.nseindia.com", "archives.nseindia.com"):
                try:
                    r = sess.get(f"https://{host}/products/content/sec_bhavdata_full_{ds}.csv", timeout=25)
                    if r.status_code != 200:
                        continue
                    df = pd.read_csv(io.StringIO(r.text), skipinitialspace=True)
                    df.columns = [c.strip() for c in df.columns]
                    df = df[df["SERIES"].str.strip() == "EQ"]
                    df["SYMBOL"] = df["SYMBOL"].str.strip()
                    sub = df[df["SYMBOL"].isin(symbols)]
                    for s, q, pc in zip(sub["SYMBOL"], pd.to_numeric(sub["DELIV_QTY"], errors="coerce"), pd.to_numeric(sub["DELIV_PER"], errors="coerce")):
                        if not np.isnan(q):
                            out[s].append(float(q))
                            per[s].append(float(pc) if not np.isnan(pc) else None)
                    last = d
                    break
                except Exception:
                    continue
        d += pd.Timedelta(days=1)
    return out, per, last


def economy(cfg):
    import yfinance as yf
    rows = []
    for name, tk in cfg["market"].items():
        try:
            h = yf.Ticker(tk).history(period="14mo", auto_adjust=False)["Close"].dropna()
            last = float(h.iloc[-1])
            r = lambda n: round((last / float(h.iloc[-n - 1]) - 1) * 100, 1) if len(h) > n else None
            rows.append({"name": name, "ticker": tk, "last": round(last, 2), "chg_1m_pct": r(21), "chg_3m_pct": r(63),
                         "above_200dma": bool(last > h.iloc[-200:].mean()) if len(h) >= 200 else None, "date": str(h.index[-1].date())})
        except Exception as e:
            rows.append({"name": name, "ticker": tk, "last": None, "error": str(e)[:60]})
    wb = []
    for label, code in cfg["world_bank"].items():
        try:
            url = f"https://api.worldbank.org/v2/country/{';'.join(cfg['countries'])}/indicator/{code}?format=json&mrnev=1&per_page=20"
            js = requests.get(url, timeout=30).json()[1]
            for x in js:
                if x.get("value") is not None:
                    wb.append({"indicator": label, "country": x["country"]["value"], "year": x["date"], "value": round(x["value"], 2)})
        except Exception as e:
            wb.append({"indicator": label, "country": "all", "year": None, "value": None, "error": str(e)[:60]})
    return rows, wb


def mood(rows):
    """Simple rule-based market mood from the market rows. Each rule is +1 when supportive."""
    g = {r["name"]: r for r in rows if r.get("last") is not None}
    rules = []
    def add(label, cond):
        if cond is not None:
            rules.append((label, bool(cond)))
    n = g.get("Nifty 50")
    if n:
        add("Nifty above 200-day average", n.get("above_200dma"))
        add("Nifty up over 1 month", None if n.get("chg_1m_pct") is None else n["chg_1m_pct"] > 0)
    v = g.get("India VIX")
    if v:
        add("India VIX below 18", v["last"] < 18)
    s = g.get("S&P 500")
    if s:
        add("S&P 500 above 200-day average", s.get("above_200dma"))
    t = g.get("US 10Y yield")
    if t and t.get("chg_1m_pct") is not None:
        add("US 10Y yield not up more than 8% in a month", t["chg_1m_pct"] < 8)
    u = g.get("USD/INR")
    if u and u.get("chg_1m_pct") is not None:
        add("Rupee not weaker than 1.5% in a month", u["chg_1m_pct"] < 1.5)
    c = g.get("Brent crude")
    if c and c.get("chg_1m_pct") is not None:
        add("Crude not up more than 10% in a month", c["chg_1m_pct"] < 10)
    score = sum(1 for _, ok in rules if ok)
    total = len(rules)
    label = "Risk-on" if total and score / total >= 0.7 else "Risk-off" if total and score / total <= 0.35 else "Neutral"
    return {"score": score, "total": total, "label": label, "rules": [{"rule": a, "met": b} for a, b in rules]}


def sector_trends(cfg):
    """Trend of each sector index versus the Nifty 500: 200/50-day averages, 3-month relative strength, weekly RSI."""
    import yfinance as yf
    from indicators import last_rsi
    bench = None
    try:
        b = yf.Ticker(cfg["benchmark"]).history(period="14mo", auto_adjust=False)["Close"].dropna()
        bench = b
    except Exception:
        pass
    out = {}
    for idx in sorted(set(cfg["map"].values())):
        try:
            h = yf.Ticker(idx).history(period="14mo", auto_adjust=False)["Close"].dropna()
            if len(h) < 120:
                out[idx] = None
                continue
            last = float(h.iloc[-1])
            r3 = (last / float(h.iloc[-64]) - 1) * 100 if len(h) > 64 else None
            rb = (float(bench.iloc[-1]) / float(bench.iloc[-64]) - 1) * 100 if bench is not None and len(bench) > 64 else None
            wk = h.resample("W-FRI").last().dropna()
            out[idx] = {"index": idx, "last": round(last, 1), "above_200dma": bool(len(h) >= 200 and last > h.iloc[-200:].mean()),
                        "above_50dma": bool(last > h.iloc[-50:].mean()), "ret_3m": None if r3 is None else round(r3, 1),
                        "rs_3m": None if r3 is None or rb is None else round(r3 - rb, 1), "rsi_w": last_rsi(wk.values), "date": str(h.index[-1].date())}
        except Exception as e:
            out[idx] = None
    return out


import re
_RISK = re.compile(r"\b(fraud|probe|penalty|penalised|penalized|defaults?|defaulted|resigns?|resignation|raids?|lawsuit|downgrades?|downgraded|insolvency|bankruptcy|scam|plunges?|crash(es)?|show[- ]cause|tax evasion|cbi|arrest(ed)?|going concern|promoter pledge|pledged|fir)\b", re.I)
_ORDER = re.compile(r"\b(orders?|contracts?|bags|wins|secures|awarded|letter of intent|loi)\b", re.I)
_DEV = re.compile(r"\b(capex|expansion|expands|acquisition|acquires|acquire|plant|capacity|launch(es|ed)?|partnership|merger|fund ?raise|qip|results|q[1-4]|quarterly|profit|revenue|dividend|bonus|split|buyback)\b", re.I)
_GOV = re.compile(r"\b(government|govt|policy|ministry|pli|subsidy|tariffs?|duty|gst|rbi|sebi|budget|tax|ban|export|import|scheme|regulat\w*)\b", re.I)


def tag_headline(title):
    tags = []
    if _ORDER.search(title): tags.append("Order")
    if _DEV.search(title): tags.append("Development")
    if _GOV.search(title): tags.append("Govt/policy")
    if _RISK.search(title): tags.append("Risk")
    return tags


def google_news(query, days, limit):
    """Headlines from Google News RSS (headline only, not verified)."""
    import xml.etree.ElementTree as ET, urllib.parse, email.utils
    url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(f"{query} when:{days}d") + "&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        r = requests.get(url, headers=UA, timeout=20)
        r.raise_for_status()
        items = ET.fromstring(r.content).findall("./channel/item")
    except Exception:
        return []
    out, seen = [], set()
    for it in items:
        title = (it.findtext("title") or "").strip()
        key = title.lower()[:60]
        if not title or key in seen:
            continue
        seen.add(key)
        src = (it.findtext("source") or "").strip()
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        try:
            date = email.utils.parsedate_to_datetime(it.findtext("pubDate")).strftime("%Y-%m-%d")
        except Exception:
            date = None
        out.append({"title": title, "source": src, "date": date, "link": it.findtext("link"), "tags": tag_headline(title)})
        if len(out) >= limit:
            break
    return out


def stock_news(sym, name, cfg):
    q = f'"{name}" share' if name else f"{sym} NSE share"
    items = google_news(q, cfg["days"], cfg["per_stock"])
    time.sleep(0.4)
    return items


def world_news(cfg):
    out = []
    for topic in cfg["world_topics"]:
        out.append({"topic": topic, "items": google_news(topic, cfg["world_days"], cfg["world_per_topic"])})
        time.sleep(0.4)
    return out
