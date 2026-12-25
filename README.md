# Bangladesh Stock Intelligence

BDSI is a research dashboard for Dhaka Stock Exchange companies. It screens evidence for business quality, valuation, turnarounds and value traps. It never places trades or promises returns.

## Current coverage

The published-source dataset covers the full DSE listed-securities directory, including shares, mutual funds, corporate debt and treasury bonds. The DSE directory provides a dated end-of-day quote snapshot for every listed security. DSE Intelligence provides market-wide company metrics and health flags for the securities where it has data, plus daily index and breadth summaries. Its data page identifies dsebd.org as its source. Financial records are currently available for two issuers: Square has selected annual figures from reports, and Beacon has rounded company highlights. These are not complete statements for both companies; market-wide summaries do not replace statements. Bangladesh Bank market reports, macroeconomic indicators and BSEC disclosures are also included. The Chittagong Stock Exchange (CSE) is not integrated yet, so this is not a combined DSE/CSE feed.

The refreshed dataset contains 628 current DSE securities, with the latest 628 end-of-day quotes dated 24 December 2026. It retains 1,256 quote records across two sessions, 827 company-metric records covering 408 securities, 818 provider health records covering 409 securities, 20,500 price observations across all 628 symbols, and 571 daily market breadth/turnover sessions. The rotating annual/interim indicator archive currently contains 1,009 sourced records for 93 company symbols; 60 of 374 eligible symbols are checked per daily run, so the first complete pass takes about a week. All 34 securities classified by DSE under Pharmaceuticals & Chemicals are included in the full-market directory and sector filter. The DSE price history begins with the full-market snapshots for most securities; longer history is available for a subset. This project currently tracks DSE listings; CSE-only listings are not included.

The price histories cover the period available from the feed and are extracted, not individually audited. The annual and interim indicators are partial market summaries, not complete statements. The dashboard labels data availability for each company and shows missing figures as N/A. The published-source watchlists can be empty when there is not enough statement evidence. The dashboard reads only published-source records from data/live.

## Open the dashboard locally

Install Python 3.12 if it is not already available. Open PowerShell in this project folder and run these commands one at a time.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

Open the local address printed by Streamlit. Keep the terminal open while using the local dashboard. Press Ctrl+C when finished.

## Navigate

Use **All DSE Securities** to search and filter the full market by sector or DSE category, sort the latest quotes, and inspect available provider metrics. Pharma is one of the sector choices, alongside every other DSE sector. Tables include CSV downloads. Company Search includes a long-term review and a downloadable research note.

## Cloud setup

The repository contains a GitHub Actions workflow and a Streamlit entry point. Scheduled jobs use the repository's versioned CSV and JSON files for persistent records. The dashboard reads those files on each deployment. Streamlit Community Cloud currently offers free hosting and can deploy from private GitHub repositories. The free service has shared resource limits and sleeps after 12 hours without traffic.

1. Keep the repository private and check the account's GitHub Actions allowance. Standard GitHub-hosted runners are free in public repositories; private repositories use the plan's included minutes. The workflow stays paused until the owner adds `BDSI_FREE_USAGE_CONFIRMED=yes` to repository Actions variables.
2. Open Actions, select BDSI scheduled research, choose Run workflow, and start with daily. Inspect the result before enabling scheduled updates.
3. Open [Streamlit Community Cloud](https://share.streamlit.io/) and sign in with GitHub.
4. Choose Create app, select this private repository and its main branch, set the entrypoint to `app.py`, and deploy on the free Community Cloud plan.
5. Check Data Sources and Verification for the latest update results. Streamlit apps can sleep after 12 hours without visitors; the first visitor wakes a sleeping app.

No custom domain, paid API, or paid AI service is required. Google Antigravity's individual plan is listed at $0/month, but it is a coding assistant, not a web host. A ready-to-paste project prompt is in [docs/ANTIGRAVITY_PROMPT.md](docs/ANTIGRAVITY_PROMPT.md).

GitHub schedules can be delayed. The GitHub workflow checks every configured source at 19:30 Bangladesh time after setup. This workspace also has a device-only daily refresh at 20:00 Bangladesh time, which updates the local data and rebuilds the ZIP when this device is available. A normal DSE refresh makes at most 64 requests to the public DSE Intelligence API, below its stated limit of 120 requests per hour per IP. DSE end-of-day prices change on trading days, Sunday through Thursday; on non-trading days the quote date remains the latest DSE session. Each run also checks BSEC releases, Bangladesh Bank market and economic reports, and the Square annual-report archive. A failed source is logged and existing records are retained; changed historical values are flagged for review. Source checks run daily, while filings and economic releases change when their publishers issue new records.

Streamlit Community Cloud and GitHub have usage limits. Check the current account allowances before activation. No paid services or AI APIs are required by this project. The project does not configure billing.

## Update data

The automatic sources cover the complete DSE directory and daily quotes, market-wide company metrics and health flags, DSE index/breadth data, a rotating archive of per-company annual and interim indicators, BSEC releases, Bangladesh Bank reports, and the Square report archive. Extracted values remain labelled as extracted. A changed source layout or failed endpoint is logged. Other company statements, disclosures and governance evidence can be imported using the templates and procedure in docs/DATA.md. Daily checking does not mean every company publishes new financial data each day, and DSE-only coverage does not include CSE-only listings.

To refresh the DSE market manually, run `python scripts/refresh_market_data.py` from the project folder. This reads the official [DSE securities directory](https://www.dse.com.bd/companies) and uses the [DSE Intelligence public API](https://www.stockchartbd.com/developers.php) for bulk fundamentals, market-health flags, daily and historical market statistics, and per-company annual/interim indicators. The per-company archive checks at most 60 symbols per day and cycles through companies with available provider metrics. Provider documentation states 120 requests per hour per IP; this job uses at most 64 provider requests in a normal run.

To build a clean ZIP archive beside the project folder, run `python scripts/build_package.py`. The archive excludes the local Python environment, caches and temporary files.

A scheduled report is saved in data/live/reports. Reports generated in the dashboard are held in the current session and can be downloaded.

## Verify the project

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
~~~

The tests cover financial calculations, point-in-time filtering, screening rules, source parsing, failed-source retention, backtesting and dashboard pages. Any synthetic test fixtures are created in memory by the tests and are not available in the dashboard or live data folder.

## Project map

- app.py contains the Streamlit dashboard.
- bdsi/data.py reads records and calculates financial metrics.
- bdsi/research.py explains screening and risk rules.
- bdsi/longterm.py summarizes long-term evidence.
- bdsi/sources.py reads public reports.
- bdsi/jobs.py runs scheduled updates and generates reports and alerts.
- bdsi/backtest.py evaluates historical screening signals.
- data/live contains published-source records used by the dashboard.
- docs/METHOD.md explains the scoring rules and limitations.
- docs/DATA.md explains record fields and imports.

## Official sources

- [Dhaka Stock Exchange all listed securities](https://www.dse.com.bd/companies)
- [Dhaka Stock Exchange](https://www.dse.com.bd/)
- [Chittagong Stock Exchange listed companies](https://www.cse.com.bd/company/listedcompanies) (reference only; not integrated)
- [StockChartBD public data feed and API limits](https://www.stockchartbd.com/developers.php)
- [Bangladesh Securities and Exchange Commission](https://www.sec.gov.bd/press-release)
- [Bangladesh Bank publication index](https://www.bb.org.bd/en/index.php/publication/recent_publications/annual/feidportal/)
- [Bangladesh Bank October 2026 capital market report](https://www.bb.org.bd/pub/monthly/capital_market/mon_capital_market_dec2026_tprybq.pdf)
- [Square Pharmaceuticals annual report archive](https://www.squarepharma.com.bd/annual-reports.php)
- [Beacon Pharmaceuticals 2024–25 annual report](https://beaconpharma.com.bd/storage/images/investor-resources/gWkTOPk0qzG0CPFRPO0qxPwKqEekHvm3DklQmXNj.pdf)

This is a research tool. Its screens are incomplete when sources are missing, and historical results do not guarantee future performance.
