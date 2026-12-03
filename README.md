# NSE Friday Scan

Every Friday at 4:15 PM IST a GitHub Action scans all NSE stocks against the strategies in `config/strategies.json`
and saves a report (Excel + web page) in `docs/reports/`.

* **Strategies:** edit `config/strategies.json` (RSI bands, breakout years, volume/delivery, fundamental limits, market-cap range).
* **Report page:** turn on GitHub Pages (Settings, Pages, Branch `main`, folder `/docs`). The page shows the latest Friday and past weeks.
* **Run now:** Actions tab, "Friday scan", Run workflow.
* **Data:** prices and fundamentals from Yahoo (free, sometimes patchy), delivery quantity from NSE bhavcopy, economy numbers from Yahoo and the World Bank.
* **Check by hand:** promoter pledge, cash flow and liquidity on Screener.in. Reports are candidates, not investment advice.
