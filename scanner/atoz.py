"""A to Z Health scoring: the same ratios, best values and PASS / WATCH / FAIL rules as Ketav's 'A to Z Health' sheet
(https://claude.ai/artifact/BKyeBcQrjcVzZzSeUcASch). Input: yearly series (oldest to latest, None when missing).
Not available from free data: promoter pledge, promoter history, FY27E/FY28E estimates, future checklist. Those are listed in 'missing'."""
import math

AREAS = ["Profitability and returns", "Growth (past to current)", "Balance sheet strength", "Cash flow and capex",
         "Efficiency (working capital)", "Valuation (current price)", "Ownership and governance"]


def _ok(x):
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def _div(a, b):
    return a / b if _ok(a) and _ok(b) and b != 0 else None


def _avg(xs):
    v = [x for x in xs if _ok(x)]
    return sum(v) / len(v) if v else None


def _cagr(a, b, years):
    if _ok(a) and _ok(b) and a > 0 and b > 0 and years > 0:
        return (b / a) ** (1 / years) - 1
    return None


def _two(latest, summary, thr, higher=True):
    """Sheet rule: PASS when latest and 5-yr summary both meet the threshold, WATCH when one does, else FAIL."""
    if not _ok(latest) or not _ok(summary):
        return None
    a, b = (latest >= thr, summary >= thr) if higher else (latest <= thr, summary <= thr)
    return "PASS" if a and b else "WATCH" if a or b else "FAIL"


def score(h, promoter=None, mcap_cr=None, cfg=None):
    """h: dict of lists (same length, oldest->latest, up to 5): sales, ebitda, dep, interest, ni, eps, equity, debt, netblock,
    cwip, assets, cur_assets, cur_liab, recv_days, inv_days, pay_days, ocf, capex (positive). Returns the scorecard dict."""
    cfg = cfg or {}
    n = max((len(v) for v in h.values()), default=0)
    g = {k: ([None] * (n - len(v)) + list(v)) for k, v in h.items()}
    G = lambda k: g.get(k, [None] * n)
    last = lambda k: G(k)[-1] if n else None
    first = lambda k: G(k)[0] if n else None
    yrs = n - 1
    R = []  # (area, name, best, latest, summary, verdict)

    def add(area, name, best, latest, summ, verdict):
        R.append({"area": area, "name": name, "best": best, "latest": None if not _ok(latest) else round(float(latest), 3),
                  "summary": None if not _ok(summ) else round(float(summ), 3), "verdict": verdict})

    def per_year(f):
        return [f(i) for i in range(n)]

    m_op = per_year(lambda i: _div(G("ebitda")[i], G("sales")[i]))
    m_np = per_year(lambda i: _div(G("ni")[i], G("sales")[i]))
    roce = per_year(lambda i: _div((G("ebitda")[i] - G("dep")[i]) if _ok(G("ebitda")[i]) and _ok(G("dep")[i]) else None,
                                   (G("equity")[i] + G("debt")[i]) if _ok(G("equity")[i]) and _ok(G("debt")[i]) else None))
    roe = per_year(lambda i: _div(G("ni")[i], G("equity")[i]))
    P = AREAS[0]
    add(P, "Operating margin", "15% or more", m_op[-1] if n else None, _avg(m_op), _two(m_op[-1] if n else None, _avg(m_op), 0.15))
    add(P, "Net profit margin", "10% or more", m_np[-1] if n else None, _avg(m_np), _two(m_np[-1] if n else None, _avg(m_np), 0.10))
    add(P, "ROCE", "20% or more", roce[-1] if n else None, _avg(roce), _two(roce[-1] if n else None, _avg(roce), 0.20))
    add(P, "ROE", "18% or more", roe[-1] if n else None, _avg(roe), _two(roe[-1] if n else None, _avg(roe), 0.18))

    A = AREAS[1]
    gy = lambda k: _div(last(k), G(k)[-2]) - 1 if n >= 2 and _ok(last(k)) and _ok(G(k)[-2]) and G(k)[-2] else None
    sc, pc, ec = _cagr(first("sales"), last("sales"), yrs), _cagr(first("ni"), last("ni"), yrs), _cagr(first("eps"), last("eps"), yrs)
    add(A, "Sales growth", "20% or more", gy("sales"), sc, _two(gy("sales"), sc, 0.20))
    add(A, "Profit growth", "20% or more", gy("ni"), pc, _two(gy("ni"), pc, 0.20))
    add(A, "EPS growth", "20% or more", gy("eps"), ec, _two(gy("eps"), ec, 0.20))
    d = pc - sc if _ok(pc) and _ok(sc) else None
    add(A, "Profit CAGR minus sales CAGR", "Above 0", None, d, None if d is None else "PASS" if d >= 0 else "WATCH")

    B = AREAS[2]
    de = per_year(lambda i: _div(G("debt")[i], G("equity")[i]))
    icr = per_year(lambda i: (99 if G("interest")[i] == 0 else _div(G("ebitda")[i] - G("dep")[i], G("interest")[i]))
                   if _ok(G("ebitda")[i]) and _ok(G("dep")[i]) and _ok(G("interest")[i]) else None)
    cr = per_year(lambda i: _div(G("cur_assets")[i], G("cur_liab")[i]))
    ocf_avg = _avg(G("ocf"))
    d_ocf_now = _div(last("debt"), last("ocf"))
    d_ocf_avg = _div(last("debt"), ocf_avg) if ocf_avg and ocf_avg > 0 else None
    add(B, "Debt to equity", "0.5 or less", de[-1] if n else None, _avg(de), _two(de[-1] if n else None, _avg(de), 0.5, False))
    add(B, "Interest coverage", "6x or more", icr[-1] if n else None, _avg(icr), _two(icr[-1] if n else None, _avg(icr), 6))
    add(B, "Current ratio", "1.2 or more", cr[-1] if n else None, _avg(cr), _two(cr[-1] if n else None, _avg(cr), 1.2))
    add(B, "Debt to OCF (years)", "Below 3", d_ocf_now, d_ocf_avg, _two(d_ocf_now, d_ocf_avg, 3, False))

    C = AREAS[3]
    fcf = per_year(lambda i: G("ocf")[i] - G("capex")[i] if _ok(G("ocf")[i]) and _ok(G("capex")[i]) else None)
    both = [i for i in range(n) if _ok(G("ocf")[i]) and _ok(G("ni")[i])]
    ocf_np_all = _div(sum(G("ocf")[i] for i in both), sum(G("ni")[i] for i in both)) if both else None
    ocf_np = _div(last("ocf"), last("ni"))
    add(C, "OCF to net profit", "0.8 or more", ocf_np, ocf_np_all, _two(ocf_np, ocf_np_all, 0.8))
    fc = [x for x in fcf if _ok(x)]
    add(C, "Free cash flow (Rs Cr)", "Positive", fcf[-1] if n else None, sum(fc) if fc else None, _two(fcf[-1] if n else None, sum(fc) if fc else None, 0))
    fcf_np = _div(fcf[-1] if n else None, last("ni"))
    fcf_np_all = _div(sum(fc), sum(x for x in G("ni") if _ok(x))) if fc else None
    add(C, "FCF to net profit", "0.5 or more", fcf_np, fcf_np_all, _two(fcf_np, fcf_np_all, 0.5))
    cx_ocf = _div(last("capex"), last("ocf"))
    cx_ocf_all = _div(sum(x for x in G("capex") if _ok(x)), sum(x for x in G("ocf") if _ok(x))) if any(_ok(x) for x in G("ocf")) else None
    add(C, "Capex to OCF", "Below 1", cx_ocf, cx_ocf_all, _two(cx_ocf, cx_ocf_all, 1.0, False))
    cx_dep = _div(last("capex"), last("dep"))
    cx_dep_all = _div(sum(x for x in G("capex") if _ok(x)), sum(x for x in G("dep") if _ok(x))) if any(_ok(x) for x in G("dep")) else None
    add(C, "Capex to depreciation", "Above 1", cx_dep, cx_dep_all, _two(cx_dep, cx_dep_all, 1.0))
    flags = []
    for i in range(1, n):
        a = [G("ni")[i - 1], G("ni")[i], G("ocf")[i - 1], G("ocf")[i]]
        flags.append(None if not all(_ok(x) for x in a) else int(a[1] > a[0] and a[3] < a[2]))
    fl = [x for x in flags if x is not None]
    if len(fl) >= 3:
        v = "FAIL" if fl[-1] == 1 and fl[-2] == 1 else "WATCH" if sum(fl) >= 1 else "PASS"
    else:
        v = None
    add(C, "Profit up but OCF down (years flagged)", "0 every year", fl[-1] if fl else None, sum(fl) if fl else None, v)
    cash_red_flag = v == "FAIL"

    E = AREAS[4]
    fat = per_year(lambda i: _div(G("sales")[i], G("netblock")[i]))
    at = per_year(lambda i: _div(G("sales")[i], G("assets")[i]))
    ccc = per_year(lambda i: G("recv_days")[i] + G("inv_days")[i] - G("pay_days")[i]
                   if all(_ok(G(k)[i]) for k in ("recv_days", "inv_days", "pay_days")) else None)
    rising = lambda s: None if n < 2 or not (_ok(s[0]) and _ok(s[-1])) else "PASS" if s[-1] >= s[0] else "WATCH"
    add(E, "Fixed asset turnover", "Rising", fat[-1] if n else None, _avg(fat), rising(fat))
    add(E, "Asset turnover", "Rising", at[-1] if n else None, _avg(at), rising(at))
    rd, idy = G("recv_days"), G("inv_days")
    add(E, "Receivable days", "Stable or falling", rd[-1] if n else None, _avg(rd),
        None if not (n >= 2 and _ok(rd[0]) and _ok(rd[-1])) else "PASS" if rd[-1] <= rd[0] * 1.05 else "FAIL")
    add(E, "Inventory days", "Stable or falling", idy[-1] if n else None, _avg(idy),
        None if not (n >= 2 and _ok(idy[0]) and _ok(idy[-1])) else "PASS" if idy[-1] <= idy[0] * 1.05 else "WATCH")
    add(E, "Cash conversion cycle (days)", "Low or falling", ccc[-1] if n else None, _avg(ccc),
        None if not (n >= 2 and _ok(ccc[0]) and _ok(ccc[-1])) else "PASS" if ccc[-1] <= ccc[0] else "WATCH")

    V = AREAS[5]
    mc = mcap_cr
    pe = _div(mc, last("ni")) if _ok(last("ni")) and last("ni") > 0 else None
    peg = _div(pe, pc * 100) if _ok(pe) and _ok(pc) and pc > 0 else None
    fy = _div(fcf[-1] if n else None, mc)
    band = lambda x, t: None if x is None else "PASS" if x <= t else "WATCH" if x <= t * 1.5 else "FAIL"
    add(V, "P/E", "Below 25", pe, None, band(pe, 25))
    add(V, "PEG", "Below 1.5", peg, None, band(peg, 1.5))
    add(V, "FCF yield", "3% or more", fy, None, None if fy is None else "PASS" if fy >= 0.03 else "WATCH")

    O = AREAS[6]
    add(O, "Promoter holding (now only)", "40% or more", None if promoter is None else promoter / 100, None,
        None if promoter is None else "PASS" if promoter >= 40 else "FAIL")

    # scorecard
    areas = []
    for a in AREAS:
        rows = [r for r in R if r["area"] == a and r["verdict"]]
        p, w, f = (sum(r["verdict"] == x for r in rows) for x in ("PASS", "WATCH", "FAIL"))
        s = p / (p + w + f) if rows else None
        areas.append({"area": a, "pass": p, "watch": w, "fail": f, "score": None if s is None else round(s, 2),
                      "status": None if s is None else "STRONG" if s >= 0.8 else "AVERAGE" if s >= 0.6 else "WEAK"})
    P_, W_, F_ = (sum(r["verdict"] == x for r in R) for x in ("PASS", "WATCH", "FAIL"))
    tot = P_ + W_ + F_
    possible = sum(1 for r in R)
    s = P_ / tot if tot else None
    min_checked = cfg.get("min_checked", 14)
    if s is None or tot < min_checked:
        verdict = "Not enough data"
    elif cash_red_flag:
        verdict = "RED FLAG: cash flow"
    else:
        verdict = "HEALTHY" if s >= 0.8 else "AVERAGE" if s >= 0.6 else "WEAK"
    missing = ["Promoter pledge (check Screener.in)", "FY27E/FY28E estimates and future checklist (your judgment)"]
    if promoter is None:
        missing.append("Promoter holding")
    return {"score_pct": None if s is None else round(s * 100), "verdict": verdict, "passed": P_, "watch": W_, "failed": F_,
            "checked": tot, "of": possible, "years": n, "areas": areas, "ratios": R, "missing": missing}


def verdict_to_fund(v):
    """Map the sheet verdict to the words used by the final verdict."""
    return {"HEALTHY": "Strong", "AVERAGE": "Good", "WEAK": "Weak", "RED FLAG: cash flow": "Weak (red flag)"}.get(v, "Not enough data")
