#!/usr/bin/env python3
"""Weekly NSE scan: runs the strategies in config/strategies.json and writes the report to docs/reports/."""
import json, os, sys, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import indicators as ind
import data as dd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "reports")


def today_ist():
    return (dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)).date()


def build(cfg, universe, daily_frames, monthly_frames, today, fetch_fund=dd.fundamentals, fetch_deliv=dd.delivery_series):
    strategies = cfg["strategies"]
    cand = {s["id"]: {} for s in strategies}
    scanned = 0
    for sym in universe:
        t = sym + ".NS"
        d, m = dd.split(daily_frames, t), dd.split(monthly_frames, t)
        if d is None or m is None:
            continue
        snap = ind.tech_snapshot(d, m, today)
        if snap is None:
            continue
        scanned += 1
        for s in strategies:
            tc = s["technical"]
            brk = None
            if "breakout" in tc:
                brk = ind.breakout_snapshot(d, m, today, tc["breakout"]["min_years"], tc["breakout"]["fresh_sessions"])
            if "rsi" in tc or "breakout" in tc:
                ok, _ = ind.evaluate_strategy({"technical": {k: v for k, v in tc.items() if k in ("rsi", "breakout")}}, snap, brk, None, None)
                if ok:
                    vol = d["Volume"].fillna(0)
                    v20 = vol.iloc[-21:-1].mean()
                    cand[s["id"]][sym] = {"snap": snap, "brk": brk, "vol_ratio_1d": round(float(vol.iloc[-1] / v20), 2) if v20 > 0 else None}
    print("scanned", scanned, {k: len(v) for k, v in cand.items()}, flush=True)

    need_deliv = sorted({sym for s in strategies if "volume_or_delivery" in s["technical"] for sym in cand[s["id"]]})
    deliv, deliv_date = ({}, None)
    if need_deliv:
        deliv, deliv_date = fetch_deliv(need_deliv, today)
    drat = {s: ind.delivery_ratio(q) for s, q in deliv.items()}

    # fundamentals for every technical candidate
    syms = sorted({sym for c in cand.values() for sym in c})
    with ThreadPoolExecutor(4) as ex:
        fund = dict(zip(syms, ex.map(fetch_fund, syms)))

    results = []
    for s in strategies:
        rows = []
        for sym, c in cand[s["id"]].items():
            tc = s["technical"]
            vr = c["brk"]["volume_ratio"] if c["brk"] else c["vol_ratio_1d"]
            dr = drat.get(sym)
            ok, why = ind.evaluate_strategy(s, c["snap"], c["brk"], vr, dr)
            if not ok:
                continue
            f = fund.get(sym, {})
            if f.get("mcap_cr") is None and f.get("shares"):
                f["mcap_cr"] = round(f["shares"] * c["snap"]["price"] / 1e7)
            lo, hi = s["mcap_cr"]
            if f.get("mcap_cr") is not None and not lo <= f["mcap_cr"] <= hi:
                continue
            passed, avail, detail = ind.fundamental_checks(f, s["fundamental"])
            g = ind.grade(passed, avail, s["fundamental"]["min_checks"])
            rows.append({"symbol": sym, "name": f.get("name") or universe.get(sym, sym), "sector": f.get("sector"), "industry": f.get("industry"),
                         "mcap_cr": f.get("mcap_cr"), **c["snap"], "breakout": c["brk"], "volume_ratio": vr, "delivery_ratio": dr,
                         "fund": {k: f.get(k) for k in ("roce", "roe", "de", "icr", "sales_cagr", "profit_cagr", "promoter", "cash_quality")},
                         "checks_passed": passed, "checks_available": avail, "grade": g, "detail": detail,
                         "pick": g in ("Strong", "Good"),
                         "verify": "Promoter pledge, cash flow and liquidity: check on Screener.in"})
        order = {"Strong": 0, "Good": 1, "Weak": 2, "Insufficient data": 3}
        rows.sort(key=lambda r: (order[r["grade"]], -r["checks_passed"], -(r["mcap_cr"] or 0)))
        results.append({"id": s["id"], "name": s["name"], "idea": s["idea"], "mcap_cr": s["mcap_cr"], "technical": s["technical"],
                        "fundamental_rules": s["fundamental"], "technical_pass": len(rows), "picks": sum(r["pick"] for r in rows), "rows": rows})
    return {"scanned": scanned, "delivery_data_to": str(deliv_date.date()) if deliv_date is not None else None, "strategies": results}


def write_outputs(report, today):
    day = str(today)
    folder = os.path.join(OUT, day)
    os.makedirs(folder, exist_ok=True)
    prev = None
    lp = os.path.join(OUT, "latest.json")
    if os.path.exists(lp):
        prev = json.load(open(lp))
        if prev.get("date") == day:
            prev = None
    if prev:
        pm = {s["id"]: {r["symbol"] for r in s["rows"]} for s in prev["strategies"]}
        for s in report["strategies"]:
            cur = {r["symbol"] for r in s["rows"]}
            s["new_this_week"] = sorted(cur - pm.get(s["id"], set()))
            s["dropped_this_week"] = sorted(pm.get(s["id"], set()) - cur)
    else:
        for s in report["strategies"]:
            s["new_this_week"], s["dropped_this_week"] = [], []
    json.dump(report, open(os.path.join(folder, "report.json"), "w"), indent=1, default=str)
    json.dump(report, open(lp, "w"), indent=1, default=str)
    idx_p = os.path.join(OUT, "index.json")
    idx = json.load(open(idx_p)) if os.path.exists(idx_p) else []
    if day not in idx:
        idx.append(day)
    json.dump(sorted(idx, reverse=True), open(idx_p, "w"))
    write_xlsx(report, os.path.join(folder, "report.xlsx"))


def write_xlsx(report, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    H = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="0A6A5C")
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Weekly NSE scan", report["date"]])
    ws.append(["Stocks scanned", report["scanned"], "Universe source", report.get("universe_source")])
    ws.append(["Delivery data to", report.get("delivery_data_to")])
    m = report["economy"]["mood"]
    ws.append(["Market mood (rule based)", m["label"], f'{m["score"]} of {m["total"]} rules met'])
    ws.append([])
    ws.append(["Strategy", "Technical pass", "Fundamental picks (Good or Strong)", "New this week", "Dropped this week"])
    for c in ws[6]:
        c.font, c.fill = H, fill
    for s in report["strategies"]:
        ws.append([f'{s["id"]} {s["name"]}', s["technical_pass"], s["picks"], ", ".join(s.get("new_this_week", [])), ", ".join(s.get("dropped_this_week", []))])
    ws.append([])
    ws.append(["Top picks per strategy"])
    ws[ws.max_row][0].font = Font(bold=True)
    for s in report["strategies"]:
        for r in [r for r in s["rows"] if r["pick"]][:10]:
            ws.append([s["id"], r["symbol"], r["name"], r["sector"], r["mcap_cr"], r["price"], r["grade"], f'{r["checks_passed"]}/{r["checks_available"]} checks'])
    ws.append([])
    ws.append(["Not investment advice. Free Yahoo data is patchy: verify promoter pledge, cash flow and liquidity on Screener.in before acting."])
    for col, w in zip("ABCDE", (34, 16, 38, 40, 40)):
        ws.column_dimensions[col].width = w
    for s in report["strategies"]:
        w = wb.create_sheet(s["id"])
        w.append([f'{s["id"]} {s["name"]}: {s["idea"]}'])
        w.append(["Technical rules", json.dumps(s["technical"])])
        w.append([])
        head = ["Symbol", "Company", "Sector", "Mcap Cr", "Price", "Day RSI", "Week RSI", "Month RSI", "Qtr RSI", "52w high", "% below 52w high",
                "Breakout date", "Old high level", "Old high age yrs", "Vol ratio", "Delivery ratio",
                "ROCE %", "ROE %", "D/E", "Int cover", "Sales CAGR %", "Profit CAGR %", "Promoter %", "Cash quality",
                "Checks passed", "Checks available", "Grade", "Verify"]
        w.append(head)
        for c in w[4]:
            c.font, c.fill = H, fill
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for r in s["rows"]:
            b = r["breakout"] or {}
            f = r["fund"]
            w.append([r["symbol"], r["name"], r["sector"], r["mcap_cr"], r["price"], r["rsi_D"], r["rsi_W"], r["rsi_M"], r["rsi_Q"], r["hi52"], r["dist_52w_pct"],
                      b.get("breakout_date"), b.get("level"), b.get("age_years"), r["volume_ratio"], r["delivery_ratio"],
                      f["roce"], f["roe"], f["de"], f["icr"], f["sales_cagr"], f["profit_cagr"], f["promoter"], f["cash_quality"],
                      r["checks_passed"], r["checks_available"], r["grade"], r["verify"]])
            col = {"Strong": "C6EFCE", "Good": "E2F0D9", "Weak": "FFC7CE"}.get(r["grade"])
            if col:
                w.cell(row=w.max_row, column=27).fill = PatternFill("solid", fgColor=col)
        w.freeze_panes = "C5"
        for i in range(1, len(head) + 1):
            w.column_dimensions[w.cell(row=4, column=i).column_letter].width = 14
        w.column_dimensions["B"].width = 30
        w.column_dimensions["C"].width = 22
    e = wb.create_sheet("Economy")
    e.append(["Market indicator", "Last", "1 month %", "3 month %", "Above 200-day avg", "Date"])
    for c in e[1]:
        c.font, c.fill = H, fill
    for r in report["economy"]["market"]:
        e.append([r["name"], r.get("last"), r.get("chg_1m_pct"), r.get("chg_3m_pct"), r.get("above_200dma"), r.get("date")])
    e.append([])
    e.append(["Mood rule", "Met"])
    for r in m["rules"]:
        e.append([r["rule"], "yes" if r["met"] else "no"])
    e.append([])
    e.append(["World Bank (latest annual)", "Country", "Year", "Value"])
    for r in report["economy"]["world_bank"]:
        e.append([r["indicator"], r["country"], r["year"], r["value"]])
    e.column_dimensions["A"].width = 44
    wb.save(path)


def main():
    cfg = json.load(open(os.path.join(ROOT, "config", "strategies.json")))
    today = today_ist()
    print("run date", today, flush=True)
    universe, src = dd.get_universe()
    syms = sorted(universe)
    tickers = [s + ".NS" for s in syms]
    print(len(tickers), "stocks from", src, flush=True)
    daily = dd.download(tickers, "2y", "1d")
    monthly = dd.download(tickers, "max", "1mo")
    report = build(cfg, universe, daily, monthly, today)
    market, wbk = dd.economy(cfg["economy"])
    report.update({"date": str(today), "universe_source": src, "economy": {"market": market, "world_bank": wbk, "mood": dd.mood(market)},
                   "disclaimer": "Candidates for your own checking, not investment advice. Verify promoter pledge, cash flow and liquidity on Screener.in."})
    write_outputs(report, today)
    print("done:", [(s["id"], s["technical_pass"], s["picks"]) for s in report["strategies"]])


if __name__ == "__main__":
    main()
