"""Excel layout for the Friday report: Summary, one sheet per strategy, Sector Trend, Economy, World News, Method."""
import json
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

INK = "14201D"
GROUPS = {"Stock": "0A6A5C", "Setup": "2F5D8A", "Support zones": "5B4B8A", "Technical": "3B6E3B", "Volume and delivery": "8A5A00",
          "Sector": "7A3E65", "Fundamentals": "1F4E5F", "News": "6B4226", "Verdict": "B3261E"}
VFILL = {"Strong candidate": "C6EFCE", "Candidate": "E2F0D9", "Watch": "FFF2CC", "Watch: check news and data": "FFE699",
         "Avoid for long term (momentum only)": "FFC7CE", "Strong": "C6EFCE", "Good": "E2F0D9", "Weak": "FFC7CE", "Weak (red flag)": "FFC7CE",
         "Not enough data": "EDEDED", "HEALTHY": "C6EFCE", "AVERAGE": "FFF2CC", "WEAK": "FFC7CE", "RED FLAG: cash flow": "FFC7CE", "STRONG": "C6EFCE", "Supportive": "C6EFCE", "Neutral": "FFF2CC", "Unknown": "EDEDED",
         "Rising delivery": "C6EFCE", "Flat delivery": "FFF2CC", "Falling delivery": "FFC7CE", "No delivery data": "EDEDED"}
thin = Side(style="thin", color="D9DFDC")
BORDER = Border(bottom=thin)


def g(d, *path):
    for p in path:
        d = d.get(p) if isinstance(d, dict) else None
        if d is None:
            return None
    return d


def news_text(r, n=3):
    return "\n".join(f"• {x['title']} ({x['source']}, {x['date']})" for x in r["news"][:n]) or "No recent headlines found"


def weakest(r):
    a = [x for x in r["atoz"]["areas"] if x["score"] is not None]
    if not a:
        return "n/a"
    w = min(a, key=lambda x: x["score"])
    return f'{w["area"]} ({round(w["score"] * 100)}%)'


def columns(sid):
    c = [("Stock", "Symbol", lambda r: r["symbol"], 12, None), ("Stock", "Company", lambda r: r["name"], 30, None),
         ("Stock", "Sector", lambda r: r["sector"], 20, None), ("Stock", "Market cap (Cr)", lambda r: r["mcap_cr"], 13, "#,##0"),
         ("Stock", "Price", lambda r: r["price"], 11, "#,##0.00")]
    if sid == "S1":
        c += [("Setup", "Breakout date", lambda r: g(r, "breakout", "breakout_date"), 13, None),
              ("Setup", "Old high level (highest of look-back)", lambda r: g(r, "breakout", "level"), 16, "#,##0.00"),
              ("Setup", "Age of old high (years)", lambda r: g(r, "breakout", "age_years"), 12, "0.0"),
              ("Setup", "52-week high", lambda r: r["hi52"], 11, "#,##0.00"), ("Setup", "% below 52-week high", lambda r: r["dist_52w_pct"], 11, "0.0")]
    elif sid == "S2":
        c += [("Setup", "52-week high", lambda r: r["hi52"], 11, "#,##0.00"), ("Setup", "% below 52-week high", lambda r: r["dist_52w_pct"], 11, "0.0")]
    else:
        c += [("Setup", "RSI cross candle (month)", lambda r: g(r, "cross", "candle"), 13, None),
              ("Setup", "Monthly RSI now", lambda r: g(r, "cross", "rsi"), 10, "0.0"), ("Setup", "Previous month RSI", lambda r: g(r, "cross", "prev_rsi"), 10, "0.0"),
              ("Setup", "Months below 60 before", lambda r: g(r, "cross", "candles_below"), 11, "0")]
    c += [("Support zones", "Weekly support", lambda r: g(r, "support", "weekly_support") or "Not near support", 30, None),
          ("Support zones", "At weekly support", lambda r: "Yes" if g(r, "support", "at_weekly_support") else "No", 10, None),
          ("Support zones", "Daily support", lambda r: g(r, "support", "daily_support") or "Not near support", 30, None),
          ("Support zones", "At daily support", lambda r: "Yes" if g(r, "support", "at_daily_support") else "No", 10, None),
          ("Technical", "Daily RSI", lambda r: r["rsi_D"], 8, "0.0"), ("Technical", "Weekly RSI", lambda r: r["rsi_W"], 8, "0.0"),
          ("Technical", "Monthly RSI", lambda r: r["rsi_M"], 8, "0.0"), ("Technical", "Quarterly RSI", lambda r: r["rsi_Q"], 8, "0.0"),
          ("Volume and delivery", "Volume vs 20-day avg (x)", lambda r: r["volume_ratio"], 11, "0.00"),
          ("Volume and delivery", "Delivery qty, last 5 days vs before (x)", lambda r: r["delivery_ratio"], 14, "0.00"),
          ("Volume and delivery", "Delivery % (5-day avg)", lambda r: r["delivery_pct_5d"], 11, "0.0"),
          ("Volume and delivery", "Delivery verdict (information)", lambda r: r["delivery_verdict"], 17, None),
          ("Sector", "Sector index used", lambda r: r["sector_index"] or "n/a", 18, None),
          ("Sector", "Sector verdict", lambda r: r["sector_verdict"], 12, None),
          ("Sector", "Sector 3-month return %", lambda r: g(r, "sector_trend", "ret_3m"), 11, "0.0"),
          ("Sector", "Sector vs market 3m (points)", lambda r: g(r, "sector_trend", "rs_3m"), 11, "0.0"),
          ("Sector", "Sector above 200-day avg", lambda r: {True: "Yes", False: "No"}.get(g(r, "sector_trend", "above_200dma"), "n/a") if r["sector_trend"] else "n/a", 11, None),
          ("Sector", "Other stocks from this sector in this scan", lambda r: r["sector_peers"], 12, "0"),
          ("Fundamentals", "A to Z score % (note only)", lambda r: r["atoz_score"], 11, "0"),
          ("Fundamentals", "A to Z verdict (note only)", lambda r: r["atoz_verdict"], 17, None),
          ("Fundamentals", "A to Z checks (pass / watch / fail)", lambda r: f'{r["atoz"]["passed"]} / {r["atoz"]["watch"]} / {r["atoz"]["failed"]} of {r["atoz"]["checked"]}', 17, None),
          ("Fundamentals", "Weakest area", lambda r: weakest(r), 26, None),
          ("Fundamentals", "ROCE %", lambda r: r["fund"]["roce"], 9, "0.0"), ("Fundamentals", "Sales growth CAGR %", lambda r: r["fund"]["sales_cagr"], 10, "0.0"),
          ("Fundamentals", "Profit growth CAGR %", lambda r: r["fund"]["profit_cagr"], 10, "0.0"), ("Fundamentals", "Debt / Equity", lambda r: r["fund"]["de"], 9, "0.00"),
          ("Fundamentals", "Cash flow / profit", lambda r: r["fund"]["cash_quality"], 9, "0.00"), ("Fundamentals", "Promoter %", lambda r: r["fund"]["promoter"], 9, "0.0"),
          ("Fundamentals", "Checks passed", lambda r: f'{r["checks_passed"]} of {r["checks_available"]}', 10, None),
          ("Fundamentals", "Red flags", lambda r: "; ".join(r["red_flags"]) or "None found", 26, None),
          ("Fundamentals", "Fundamental verdict (weekly scan)", lambda r: r["fund_verdict"], 15, None),
          ("News", "News flags", lambda r: ", ".join(r["news_tags"]) or "None", 18, None),
          ("News", "Latest headlines (unverified)", lambda r: news_text(r), 70, None),
          ("Verdict", "FINAL VERDICT", lambda r: r["final"], 24, None),
          ("Verdict", "Check by hand", lambda r: r["verify"], 34, None)]
    return c


def style_header(ws, row, text, fill, span=None):
    c = ws.cell(row=row, column=1, value=text)
    c.font = Font(bold=True, color="FFFFFF")
    c.fill = PatternFill("solid", fgColor=fill)


def write_atoz_sheet(wb, report):
    from atoz import AREAS
    ws = wb.create_sheet("A to Z Scorecard")
    ws["A1"] = "A to Z Health scorecard: every Strong candidate or Candidate, area by area (share of PASS among checkable ratios)"
    ws["A1"].font = Font(bold=True, size=12)
    heads = ["Strategy", "Symbol", "Company", "SCORE (%)", "Verdict"] + [a.split(" (")[0] for a in AREAS] + ["Checks (P / W / F)", "Fails and watches"]
    for i, h in enumerate(heads, 1):
        c = ws.cell(row=3, column=i, value=h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E5F")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    row = 3
    for s in report["strategies"]:
        for r in [r for r in s["rows"] if r["final"] in ("Strong candidate", "Candidate")]:
            az = r["atoz"]
            row += 1
            bad = "; ".join(f'{x["name"]} ({x["verdict"]})' for x in az["ratios"] if x["verdict"] in ("FAIL", "WATCH"))
            vals = [s["id"], r["symbol"], r["name"], az["score_pct"], az["verdict"]] + [a["score"] for a in az["areas"]] + \
                   [f'{az["passed"]} / {az["watch"]} / {az["failed"]}', bad or "None"]
            for i, v in enumerate(vals, 1):
                c = ws.cell(row=row, column=i, value=v)
                if i == 5 and v in VFILL:
                    c.fill = PatternFill("solid", fgColor=VFILL[v])
                if 6 <= i <= 5 + len(AREAS):
                    c.number_format = "0%"
                    if isinstance(v, (int, float)):
                        c.fill = PatternFill("solid", fgColor="C6EFCE" if v >= 0.8 else "FFF2CC" if v >= 0.6 else "FFC7CE")
                if i == len(vals):
                    c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.cell(row=row + 2, column=1, value="Not scored from free data: promoter pledge, FY27E/FY28E estimates, future checklist. Open your A to Z Health sheet for those. Blank area = no checkable ratio.").font = Font(italic=True, color="5A6A66")
    for col, w in zip("ABCDEFGHIJKLMN", (9, 14, 30, 11, 18, 13, 13, 13, 13, 13, 13, 13, 14, 70)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "D4"


def write_strategy_sheet(wb, s):
    ws = wb.create_sheet(s["id"])
    ws["A1"] = f'{s["id"]}  {s["name"]}'
    ws["A1"].font = Font(bold=True, size=14, color=INK)
    ws["A2"] = s["idea"]
    ws["A3"] = "Technical rules: " + json.dumps(s["technical"]) + ("   Market cap filter (Cr): " + str(s["mcap_cr"]) if s.get("mcap_cr") else "   No market cap filter (number shown in sheet)")
    ws["A3"].font = Font(color="5A6A66")
    cols = columns(s["id"])
    hr = 5
    start = 0
    for i, (grp, head, fn, w, fmt) in enumerate(cols):
        if i == len(cols) - 1 or cols[i + 1][0] != grp:
            ws.merge_cells(start_row=hr - 1, start_column=start + 1, end_row=hr - 1, end_column=i + 1)
            cell = ws.cell(row=hr - 1, column=start + 1, value=grp)
            cell.fill = PatternFill("solid", fgColor=GROUPS[grp])
            cell.font = Font(bold=True, color="FFFFFF")
            cell.alignment = Alignment(horizontal="center")
            start = i + 1
        h = ws.cell(row=hr, column=i + 1, value=head)
        h.font = Font(bold=True, color="FFFFFF")
        h.fill = PatternFill("solid", fgColor=GROUPS[grp])
        h.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[get_column_letter(i + 1)].width = w
    ws.row_dimensions[hr].height = 48
    if not s["rows"]:
        ws.cell(row=hr + 1, column=1, value="No stock passed the technical rules this week.")
    for ri, r in enumerate(s["rows"], start=hr + 1):
        for ci, (grp, head, fn, w, fmt) in enumerate(cols, start=1):
            cell = ws.cell(row=ri, column=ci, value=fn(r))
            cell.border = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=head in ("Latest headlines (unverified)", "Red flags", "Weekly support", "Daily support", "Check by hand"))
            if fmt:
                cell.number_format = fmt
            v = cell.value
            if isinstance(v, str) and v in VFILL:
                cell.fill = PatternFill("solid", fgColor=VFILL[v])
            if head == "FINAL VERDICT":
                cell.font = Font(bold=True)
            if head in ("At weekly support", "At daily support") and v == "Yes":
                cell.fill = PatternFill("solid", fgColor="C6EFCE")
            if head == "News flags" and isinstance(v, str) and "Risk" in v:
                cell.fill = PatternFill("solid", fgColor="FFC7CE")
        ws.row_dimensions[ri].height = 62
    ws.freeze_panes = ws.cell(row=hr + 1, column=3)
    ws.auto_filter.ref = f"A{hr}:{get_column_letter(len(cols))}{max(hr + 1, hr + len(s['rows']))}"


def write_xlsx(report, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    m = report["economy"]["mood"]
    ws["A1"] = "Friday scan report"
    ws["A1"].font = Font(bold=True, size=16, color=INK)
    ws["A2"] = f'{report["date"]}   |   {report["scanned"]:,} stocks scanned   |   delivery data to {report.get("delivery_data_to")}   |   universe: {report.get("universe_source")}'
    ws["A3"] = f'Market mood (rule based): {m["label"]}  ({m["score"]} of {m["total"]} rules met)'
    ws["A3"].font = Font(bold=True)
    ws["A3"].fill = PatternFill("solid", fgColor={"Risk-on": "C6EFCE", "Neutral": "FFF2CC", "Risk-off": "FFC7CE"}.get(m["label"], "FFFFFF"))
    mk = {x["name"]: x for x in report["economy"]["market"] if x.get("last") is not None}
    ws["A4"] = "   ".join(f'{k}: {mk[k]["last"]:,.2f} ({mk[k].get("chg_1m_pct")}% 1m)' for k in ("Nifty 50", "India VIX", "USD/INR", "Brent crude", "US 10Y yield") if k in mk)
    ws["A4"].font = Font(color="5A6A66")
    row = 6
    heads = ["Strategy", "Technical pass", "Candidates (verdict Strong or Candidate)", "New this week", "Dropped this week"]
    for i, h in enumerate(heads, 1):
        c = ws.cell(row=row, column=i, value=h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0A6A5C")
        c.alignment = Alignment(wrap_text=True)
    for s in report["strategies"]:
        row += 1
        for i, v in enumerate([f'{s["id"]}  {s["name"]}', s["technical_pass"], s["picks"], ", ".join(s.get("new_this_week", [])), ", ".join(s.get("dropped_this_week", []))], 1):
            ws.cell(row=row, column=i, value=v).alignment = Alignment(wrap_text=True, vertical="top")
    row += 2
    ws.cell(row=row, column=1, value="Best stocks this week (final verdict Strong candidate or Candidate)").font = Font(bold=True, size=12)
    row += 1
    heads = ["Strategy", "Symbol", "Company", "Sector", "Market cap (Cr)", "Price", "FINAL VERDICT", "Fundamental verdict (weekly scan)", "Sector verdict", "Delivery verdict", "News flags", "A to Z (note only)"]
    for i, h in enumerate(heads, 1):
        c = ws.cell(row=row, column=i, value=h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="B3261E")
        c.alignment = Alignment(wrap_text=True)
    seen = {}
    for s in report["strategies"]:
        for r in s["rows"]:
            seen.setdefault(r["symbol"], []).append(s["id"])
    for s in report["strategies"]:
        for r in [r for r in s["rows"] if r["final"] in ("Strong candidate", "Candidate")][:10]:
            row += 1
            multi = len(seen[r["symbol"]]) > 1
            vals = [s["id"], r["symbol"] + (f'  (also {", ".join(x for x in seen[r["symbol"]] if x != s["id"])})' if multi else ""), r["name"], r["sector"], r["mcap_cr"], r["price"],
                    r["final"], r["fund_verdict"], r["sector_verdict"], r["delivery_verdict"], ", ".join(r["news_tags"]) or "None",
                    "n/a" if r["atoz_score"] is None else f'{r["atoz_score"]}%  {r["atoz_verdict"]}']
            for i, v in enumerate(vals, 1):
                c = ws.cell(row=row, column=i, value=v)
                if isinstance(v, str) and v in VFILL:
                    c.fill = PatternFill("solid", fgColor=VFILL[v])
                if i == 5:
                    c.number_format = "#,##0"
                if i == 6:
                    c.number_format = "#,##0.00"
    row += 2
    ws.cell(row=row, column=1, value="Candidates for your own checking, not investment advice. News is headline only and unverified. Check promoter pledge, cash flow and liquidity on Screener.in.").font = Font(italic=True, color="5A6A66")
    for col, w in zip("ABCDEFGHIJKL", (34, 22, 30, 22, 16, 12, 28, 18, 14, 18, 24, 20)):
        ws.column_dimensions[col].width = w
    for s in report["strategies"]:
        write_strategy_sheet(wb, s)
    write_atoz_sheet(wb, report)
    st = wb.create_sheet("Sector Trend")
    st.append(["Sector index (Yahoo)", "Level", "Above 200-day avg", "Above 50-day avg", "3-month return %", "vs Nifty 500 (points)", "Weekly RSI", "Verdict", "Yahoo sectors using this index"])
    for c in st[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="7A3E65")
    import indicators as ind
    cfgmap = {}
    try:
        cfgmap = json.load(open("config/strategies.json"))["sector_index"]["map"]
    except Exception:
        pass
    for t in report.get("sector_table", []):
        used = ", ".join(k for k, v in cfgmap.items() if v == t["index"])
        v = ind.sector_verdict(t)
        st.append([t["index"], t["last"], "Yes" if t["above_200dma"] else "No", "Yes" if t["above_50dma"] else "No", t["ret_3m"], t["rs_3m"], t["rsi_w"], v, used])
        st.cell(row=st.max_row, column=8).fill = PatternFill("solid", fgColor=VFILL.get(v, "FFFFFF"))
    st.append([])
    st.append(["Sector verdict: Supportive when at least 3 of 4 hold (above 200-day, above 50-day, beating Nifty 500 over 3 months, weekly RSI above 50). Some Yahoo sectors share a proxy index."])
    for i, w in enumerate((24, 12, 14, 14, 14, 16, 11, 13, 40), 1):
        st.column_dimensions[get_column_letter(i)].width = w
    e = wb.create_sheet("Economy")
    e.append(["Market indicator", "Last", "1 month %", "3 month %", "Above 200-day avg", "Date"])
    for c in e[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0A6A5C")
    for r in report["economy"]["market"]:
        e.append([r["name"], r.get("last"), r.get("chg_1m_pct"), r.get("chg_3m_pct"), r.get("above_200dma"), r.get("date")])
    e.append([])
    e.append(["Mood rule", "Met"])
    e.cell(row=e.max_row, column=1).font = Font(bold=True)
    for r in m["rules"]:
        e.append([r["rule"], "yes" if r["met"] else "no"])
    e.append([])
    e.append(["World Bank (latest annual)", "Country", "Year", "Value"])
    e.cell(row=e.max_row, column=1).font = Font(bold=True)
    for r in report["economy"]["world_bank"]:
        e.append([r["indicator"], r["country"], r["year"], r["value"]])
    e.column_dimensions["A"].width = 46
    wn = wb.create_sheet("World and Govt News")
    wn.append(["Topic", "Headline", "Source", "Date", "Tags", "Link"])
    for c in wn[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="6B4226")
    for t in report["economy"].get("world_news", []):
        for it in t["items"]:
            wn.append([t["topic"], it["title"], it["source"], it["date"], ", ".join(it["tags"]), it["link"]])
    for col, w in zip("ABCDEF", (34, 90, 22, 12, 22, 50)):
        wn.column_dimensions[col].width = w
    me = wb.create_sheet("Method")
    for line in ["HOW TO READ THIS REPORT", "",
                 "S1  52-week multi-year breakout: close above the highest monthly high of the last 2+ years, on a 52-week closing high within the last 5 sessions.",
                 "S2  RSI trend pullback: quarterly RSI > 60, monthly > 68, weekly > 50, daily between 30 and 52. Monthly and quarterly use closed candles.",
                 "S3  Monthly RSI cross 60: closed monthly RSI crosses above 60 after at least 18 months below it. Market cap 500 to 20,000 Cr.",
                 "", "Support zones: nearest swing low or moving average within 3.5% below the price, on the daily and weekly chart.",
                 "Delivery verdict (information only): last 5 sessions' delivery quantity vs the 20 sessions before. Rising at 1.2x or more, falling below 0.8x.",
                 "Sector verdict: sector index above 200-day and 50-day averages, beating Nifty 500 over 3 months, weekly RSI above 50. Supportive at 3 of 4.",
                 "A TO Z SCORE (%): the share of PASS among all checkable ratios of your 'A to Z Health' sheet (profitability, growth, balance sheet, cash flow and capex, efficiency, valuation, promoter holding). 80+ HEALTHY, 60-79 AVERAGE, below 60 WEAK.",
                 "   A cash-flow red flag (profit up but operating cash flow down two years running) makes it RED FLAG. With fewer than 14 checkable ratios it shows Not enough data.",
                 "   Not available from free data (check by hand in your sheet): promoter pledge, FY27E/FY28E estimates, future checklist, promoter history. Free data gives about 4 years, not 5.",
                 "   NOTE ONLY: the A to Z result is kept separate. It does NOT change the fundamental verdict or the final verdict, which come only from the weekly scan checks below.",
                 "Fundamental verdict (weekly scan, major long-term checks): ROCE >= 20, sales growth >= 20, profit growth >= 20, debt/equity <= 0.5, cash flow >= 0.7x profit, promoter >= 40.",
                 "   Strong = 5 or more checks pass. Good = 4. Any red flag (D/E above 1, cash flow below 0.5x profit, profit shrinking, promoter below 25) makes it Weak.",
                 "Final verdict: Strong candidate = Strong fundamentals + Supportive sector + no news risk. Candidate = Strong or Good fundamentals + sector not Weak + no news risk.",
                 "   Watch = missing data or a news risk to check. Avoid for long term = weak fundamentals (chart only).",
                 "News: Google News headlines for the last 30 days, tagged Order, Development, Govt/policy or Risk by keywords. Headline only, unverified: open the source before relying on it.",
                 "", "Free Yahoo data is patchy. Promoter pledge cannot be read from it: check on Screener.in. This is a list of candidates for your own checking, not investment advice."]:
        me.append([line])
    me["A1"].font = Font(bold=True, size=13)
    me.column_dimensions["A"].width = 160
    wb.save(path)
