#!/usr/bin/env python3
"""Weekly NSE scan: runs the strategies in config/strategies.json and writes the report to docs/reports/."""
import json, os, sys, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import indicators as ind
import data as dd
import atoz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "reports")
VORDER = {"Strong candidate": 0, "Candidate": 1, "Watch": 2, "Watch: check news and data": 3, "Avoid for long term (momentum only)": 4}


def today_ist():
    return (dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)).date()


def build(cfg, universe, daily_frames, monthly_frames, today, fetch_fund=dd.fundamentals, fetch_deliv=dd.delivery_series,
          fetch_sector=dd.sector_trends, fetch_news=dd.stock_news):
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
        sup = None
        for s in strategies:
            tc = s["technical"]
            brk = ind.breakout_snapshot(d, m, today, tc["breakout"]["min_years"], tc["breakout"]["fresh_sessions"]) if "breakout" in tc else None
            crs = ind.cross_snapshot(m, today, tc["cross"]["level"], tc["cross"]["min_candles_below"]) if "cross" in tc else None
            ok, _ = ind.evaluate_strategy(s, snap, brk, crs)
            if ok:
                sup = sup or ind.support_zones(d, today, cfg["support"])
                vol = d["Volume"].fillna(0)
                v20 = vol.iloc[-21:-1].mean()
                cand[s["id"]][sym] = {"snap": snap, "brk": brk, "cross": crs, "support": sup,
                                      "vol_ratio": (brk or {}).get("volume_ratio") or (round(float(vol.iloc[-1] / v20), 2) if v20 > 0 else None)}
    print("scanned", scanned, {k: len(v) for k, v in cand.items()}, flush=True)

    syms = sorted({sym for c in cand.values() for sym in c})
    deliv, per, deliv_date = fetch_deliv(syms, today) if syms else ({}, {}, None)
    drat = {s: ind.delivery_ratio(q) for s, q in deliv.items()}
    dper = {s: (round(sum(x for x in p[-5:] if x is not None) / max(1, len([x for x in p[-5:] if x is not None])), 1) if p else None) for s, p in per.items()}
    with ThreadPoolExecutor(2) as ex:
        fund = dict(zip(syms, ex.map(fetch_fund, syms)))
    missing = [x for x in syms if not fund[x].get("sector")]
    print("sector missing for", len(missing), "stocks; retrying slowly", flush=True)
    for x in missing[:120]:
        import time
        time.sleep(2.0)
        again = fetch_fund(x)
        if again.get("sector") or again.get("promoter") is not None:
            fund[x] = again
    sectors = fetch_sector(cfg["sector_index"]) if syms else {}
    news = {sym: fetch_news(sym, universe.get(sym), cfg["news"]) for sym in syms}

    def sector_of(f):
        sec, indu = f.get("sector"), (f.get("industry") or "")
        idx = cfg["sector_index"]["map"].get(sec)
        if sec == "Consumer Cyclical" and "Auto" not in indu:
            idx = None
        return sec, idx

    results = []
    for s in strategies:
        rows = []
        for sym, c in cand[s["id"]].items():
            f = fund.get(sym, {})
            if f.get("mcap_cr") is None and f.get("shares"):
                f["mcap_cr"] = round(f["shares"] * c["snap"]["price"] / 1e7)
            if s.get("mcap_cr") and f.get("mcap_cr") is not None and not s["mcap_cr"][0] <= f["mcap_cr"] <= s["mcap_cr"][1]:
                continue
            passed, avail, detail, flags, fv = ind.fundamental_verdict(f, cfg["fundamental"])
            az = atoz.score(f.get("hist") or {}, f.get("promoter"), f.get("mcap_cr"), cfg.get("atoz", {}))
            old_fv = fv
            if cfg.get("atoz", {}).get("drives_verdict", True) and az["verdict"] != "Not enough data":
                fv = atoz.verdict_to_fund(az["verdict"])
            sec, idx = sector_of(f)
            trend = sectors.get(idx) if idx else None
            sv = ind.sector_verdict(trend)
            nitems = news.get(sym, [])
            ntags = sorted({tg for it in nitems for tg in it["tags"]})
            risk = "Risk" in ntags
            dv = ind.delivery_verdict(drat.get(sym), cfg["delivery"])
            rows.append({"symbol": sym, "name": universe.get(sym, sym), "sector": sec, "industry": f.get("industry"), "mcap_cr": f.get("mcap_cr"),
                         **c["snap"], "breakout": c["brk"], "cross": c["cross"], "support": c["support"],
                         "volume_ratio": c["vol_ratio"], "delivery_ratio": drat.get(sym), "delivery_pct_5d": dper.get(sym), "delivery_verdict": dv,
                         "sector_index": idx, "sector_trend": trend, "sector_verdict": sv,
                         "fund": {k: f.get(k) for k in ("roce", "sales_cagr", "profit_cagr", "de", "cash_quality", "promoter")},
                         "atoz": az, "atoz_score": az["score_pct"], "atoz_verdict": az["verdict"], "old_fund_verdict": old_fv,
                         "checks_passed": passed, "checks_available": avail, "fund_verdict": fv, "red_flags": flags, "detail": detail,
                         "news": nitems, "news_tags": ntags, "news_risk": risk,
                         "final": ind.final_verdict(fv, sv, risk),
                         "verify": "Promoter pledge, cash flow, liquidity: check on Screener.in"})
        for r in rows:
            r["sector_peers"] = sum(1 for o in rows if o is not r and o["sector"] and o["sector"] == r["sector"])
        rows.sort(key=lambda r: (VORDER.get(r["final"], 9), -(r["atoz_score"] or 0), -r["checks_passed"], -(r["mcap_cr"] or 0)))
        results.append({"id": s["id"], "name": s["name"], "idea": s["idea"], "mcap_cr": s["mcap_cr"], "technical": s["technical"],
                        "technical_pass": len(rows), "picks": sum(1 for r in rows if r["final"] in ("Strong candidate", "Candidate")), "rows": rows})
    sector_table = [{"sector": k, **v} for k, v in sectors.items() if v] if sectors else []
    return {"scanned": scanned, "delivery_data_to": str(deliv_date.date()) if deliv_date is not None else None,
            "strategies": results, "sector_table": sector_table}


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
    pm = {s["id"]: {r["symbol"] for r in s["rows"]} for s in prev["strategies"]} if prev else {}
    for s in report["strategies"]:
        cur = {r["symbol"] for r in s["rows"]}
        s["new_this_week"] = sorted(cur - pm[s["id"]]) if s["id"] in pm else []
        s["dropped_this_week"] = sorted(pm[s["id"]] - cur) if s["id"] in pm else []
    json.dump(report, open(os.path.join(folder, "report.json"), "w"), indent=1, default=str)
    json.dump(report, open(lp, "w"), indent=1, default=str)
    idx_p = os.path.join(OUT, "index.json")
    idx = json.load(open(idx_p)) if os.path.exists(idx_p) else []
    if day not in idx:
        idx.append(day)
    json.dump(sorted(idx, reverse=True), open(idx_p, "w"))
    import xlsx_report
    xlsx_report.write_xlsx(report, os.path.join(folder, "report.xlsx"))


def main():
    cfg = json.load(open(os.path.join(ROOT, "config", "strategies.json")))
    today = today_ist()
    print("run date", today, flush=True)
    if os.environ.get("SKIP_IF_EXISTS") and os.path.exists(os.path.join(OUT, str(today), "report.xlsx")):
        print("Today's report already exists; backup run skipped.")
        return
    universe, src = dd.get_universe()
    syms = sorted(universe)
    tickers = [s + ".NS" for s in syms]
    print(len(tickers), "stocks from", src, flush=True)
    daily = dd.download(tickers, "2y", "1d")
    monthly = dd.download(tickers, "max", "1mo")
    report = build(cfg, universe, daily, monthly, today)
    market, wbk = dd.economy(cfg["economy"])
    report.update({"date": str(today), "universe_source": src,
                   "economy": {"market": market, "world_bank": wbk, "mood": dd.mood(market), "world_news": dd.world_news(cfg["news"])},
                   "disclaimer": "Candidates for your own checking, not investment advice. News is headline only (Google News), unverified. Verify promoter pledge, cash flow and liquidity on Screener.in."})
    write_outputs(report, today)
    print("done:", [(s["id"], s["technical_pass"], s["picks"]) for s in report["strategies"]])


if __name__ == "__main__":
    main()
