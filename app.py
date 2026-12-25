"""BDSI research dashboard. Run with streamlit run app.py."""
from datetime import date
from pathlib import Path
import json
import pandas as pd
import streamlit as st
from bdsi.data import ROOT, SCHEMAS, as_of, calculate_history, load_dataset, latest_price, number
from bdsi.research import analyse, research_report
from bdsi.backtest import run_backtest

st.set_page_config(page_title="BDSI | Bangladesh Stock Intelligence", page_icon="📊",
                   layout="wide", initial_sidebar_state="expanded")
st.markdown("""
<style>
.block-container {padding-top: 2rem; max-width: 1500px}
[data-testid="stSidebar"] {border-right: 1px solid rgba(128,128,128,.22)}
.bdsi-kicker {font-size: .76rem; letter-spacing: .15em; font-weight: 700; color: #12877d}
.bdsi-rule {height: 3px; width: 52px; background: #12877d; border-radius: 3px; margin: .4rem 0 1rem}
</style>
""", unsafe_allow_html=True)
PAGES = ["Market Overview", "All DSE Securities", "Company Search", "Quality Watchlist", "Potential Undervaluation",
         "Turnaround Candidates", "Value Trap Warnings", "Financial Statements",
         "Company Comparison", "Risk Analysis", "Sector Research", "News and Disclosures",
         "Historical Backtesting", "Saved Research Reports", "Data Sources and Verification"]
WATCH = {"Quality Watchlist": "Quality", "Potential Undervaluation": "Potential undervaluation",
         "Turnaround Candidates": "Turnaround", "Value Trap Warnings": "Value trap warning"}

st.sidebar.markdown("## BDSI")
st.sidebar.caption("Bangladesh Stock Intelligence")
page = st.sidebar.selectbox("Research pages", PAGES)
cutoff = st.sidebar.date_input("Research date", value=date.today(), max_value=date.today())
st.sidebar.caption("Only records available by the research date are used.")
st.sidebar.divider()
st.sidebar.caption("Research only. No trading or return guarantees.")

@st.cache_data(ttl=60)
def dataset():
    return load_dataset()

@st.cache_data(ttl=60)
def screening(day):
    data = load_dataset()
    return {s: analyse(data, s, day) for s in data["companies"]["symbol"]}

data = dataset()
results = screening(cutoff.isoformat())
companies = data["companies"].sort_values("symbol")
pharma_companies = companies[companies["sector"].str.contains("pharm|chemical", case=False, na=False)]
financial_symbols = set(as_of(data["financials"], cutoff)["symbol"])
price_symbols = set(as_of(data["prices"], cutoff)["symbol"])
market_indicators = as_of(data["market_fundamentals"], cutoff)
market_indicator_symbols = set(market_indicators["symbol"])
quotes = as_of(data["quotes"], cutoff)
quote_symbols = set(quotes["symbol"])
company_metrics = as_of(data["company_metrics"], cutoff)
company_metric_symbols = set(company_metrics["symbol"])
market_health = as_of(data["market_health"], cutoff)
daily_market = as_of(data["market_daily"], cutoff).sort_values("date")
st.markdown('<div class="bdsi-kicker">BANGLADESH STOCK INTELLIGENCE</div><div class="bdsi-rule"></div>',
            unsafe_allow_html=True)
st.title(page)
st.info(f"The DSE directory contains {len(companies)} listed securities across all sectors. "
        f"{len(pharma_companies)} are classified under Pharmaceuticals & Chemicals. "
        f"Daily end-of-day quotes are available for {len(quote_symbols)}; market-wide company metrics "
        f"for {len(company_metric_symbols)}; annual/interim market indicators for "
        f"{len(market_indicator_symbols)}; issuer financial statements for {len(financial_symbols)}. "
        "Source dates and gaps are shown in the data tables.")
run_log = ROOT / "data" / "live" / "runs.jsonl"
if run_log.exists():
    try:
        events = [json.loads(line) for line in run_log.read_text(encoding="utf-8").splitlines() if line.strip()]
        if events:
            latest = events[-1]
            ok = sum(row.get("status") == "ok" for row in latest.get("results", []))
            failed = sum(row.get("status") == "failed" for row in latest.get("results", []))
            st.caption(f"Last source check: {latest.get('time', 'unknown')} Bangladesh time · "
                       f"{ok} sources succeeded · {failed} failed. DSE quotes use the latest trading session.")
    except (OSError, json.JSONDecodeError):
        st.caption("The latest source check record could not be read.")

def table(frame, name):
    if frame is None or frame.empty:
        st.caption("No records available for this selection.")
        return
    st.dataframe(frame, use_container_width=True, hide_index=True)
    st.download_button("Download CSV", frame.to_csv(index=False).encode("utf-8-sig"),
                       file_name=name + ".csv", mime="text/csv", key="download_" + name)

def fmt(value, kind="number"):
    v = number(value)
    if v is None:
        return "N/A"
    if kind == "percent": return f"{v:.1%}"
    if kind == "ratio": return f"{v:.2f}×"
    if kind == "bdt": return f"BDT {v:,.2f}"
    return f"{v:,.2f}"

def picker(label="Company"):
    if companies.empty:
        st.caption("No companies have been imported.")
        return None
    labels = {r.symbol: f"{r.symbol} · {r.name}" for r in companies.itertuples()}
    return st.selectbox(label, list(labels), format_func=lambda x: labels[x])

def summary_rows(symbols=None):
    rows = []
    for c in companies.itertuples():
        if symbols is not None and c.symbol not in symbols:
            continue
        r = results[c.symbol]
        latest = r.get("latest", {})
        market_cap = number(c.market_cap_mn) if c.market_cap_as_of <= cutoff.isoformat() else None
        rows.append({"Symbol": c.symbol, "Company": c.name, "Sector": c.sector,
                     "DSE category": c.market_category or "N/A",
                     "Market cap · BDT mn": market_cap,
                     "Financial history": "Available" if c.symbol in financial_symbols else "Not loaded",
                     "Price history": "Available" if c.symbol in price_symbols else "Not loaded",
                     "Market indicators": "Available" if c.symbol in company_metric_symbols or
                     c.symbol in market_indicator_symbols else "Not loaded",
                     "DSE profile": c.dse_profile_url,
                     "Fiscal end": latest.get("fiscal_end", "N/A"),
                     "Risk": r.get("risk"), "Risk class": r.get("risk_label", "N/A"),
                     "Lists": ", ".join(r["lists"]) or "None", "Confidence": r["confidence"]})
    return pd.DataFrame(rows)

def show_thesis(symbol):
    r = results[symbol]
    st.subheader(symbol + " research note")
    current_quote = quotes[quotes["symbol"] == symbol].sort_values("date")
    if not current_quote.empty:
        quote = current_quote.iloc[-1]
        st.metric("Latest DSE EOD price", fmt(quote.get("last_price"), "bdt"),
                  None if number(quote.get("change_percent")) is None else
                  f"{number(quote.get('change_percent')):+.2f}%")
        st.caption(f"Snapshot {quote['date']} · Retrieved {quote['retrieved_on']} · DSE source")
    st.write("Screening status", r["status"], "· Confidence", r["confidence"])
    st.write("Lists", ", ".join(r["lists"]) or "None")
    if "risk" in r:
        st.write("Risk", f"{r['risk']}/100", "·", r["risk_label"])
        last = r["latest"]
        st.caption(f"Fiscal end {last['fiscal_end']} · Available {last['available_on']} · "
                   f"Retrieved {last['retrieved_on']} · {last['verification']}")
        st.write("Source", last["source_url"])
    for label, key in (("Positive evidence", "positive"), ("Negative evidence", "negative"),
                       ("Possible catalysts", "catalysts"), ("Thesis invalidation", "invalidation"),
                       ("Missing information", "missing")):
        st.markdown("**" + label + "**")
        if r[key]:
            for item in r[key]: st.write("• " + item)
        else:
            st.caption("None recorded.")
    st.download_button("Download research report", research_report(data, symbol, cutoff.isoformat()),
                       file_name=symbol + ".md", mime="text/markdown")

def full_market_table():
    listings = companies[["symbol", "name", "sector", "market_category", "dse_profile_url"]].copy()
    latest_quotes = quotes.sort_values(["symbol", "date"]).drop_duplicates("symbol", keep="last")
    quote_fields = ["symbol", "date", "last_price", "change_percent", "volume", "market_cap_mn",
                    "pe", "dividend_yield_percent", "source_url", "retrieved_on"]
    latest_quotes = latest_quotes[[field for field in quote_fields if field in latest_quotes]].rename(
        columns={"date": "Quote date", "last_price": "Last price · BDT", "change_percent": "Change · %",
                 "volume": "Volume", "market_cap_mn": "Market cap · BDT mn", "pe": "DSE P/E",
                 "dividend_yield_percent": "Dividend yield · %", "source_url": "Quote source",
                 "retrieved_on": "Quote retrieved"})
    latest_metrics = company_metrics.sort_values(["symbol", "available_on", "reported_year"]).drop_duplicates(
        "symbol", keep="last")
    metric_fields = ["symbol", "reported_year", "eps", "nav_per_share", "roe_percent", "profit_mn", "available_on"]
    latest_metrics = latest_metrics[[field for field in metric_fields if field in latest_metrics]].rename(
        columns={"reported_year": "Provider report year", "eps": "Provider EPS",
                 "nav_per_share": "Provider NAV/share", "roe_percent": "Provider ROE · %",
                 "profit_mn": "Provider profit · BDT mn", "available_on": "Provider data available"})
    latest_health = market_health.sort_values(["symbol", "available_on"]).drop_duplicates("symbol", keep="last")
    health_fields = ["symbol", "health_score", "band", "available_on"]
    latest_health = latest_health[[field for field in health_fields if field in latest_health]].rename(
        columns={"health_score": "Provider health score", "band": "Provider health band",
                 "available_on": "Health data available"})
    listings = listings.rename(columns={"symbol": "Symbol", "name": "Company", "sector": "Sector",
                                        "market_category": "DSE category", "dse_profile_url": "DSE profile"})
    listings = listings.merge(latest_quotes, left_on="Symbol", right_on="symbol", how="left").drop(columns="symbol")
    listings = listings.merge(latest_metrics, left_on="Symbol", right_on="symbol", how="left").drop(columns="symbol")
    listings = listings.merge(latest_health, left_on="Symbol", right_on="symbol", how="left").drop(columns="symbol")
    listings["Issuer financial records"] = listings["Symbol"].map(
        lambda symbol: "Available" if symbol in financial_symbols else "Not loaded")
    return listings

market_listings = full_market_table()

if page == "Market Overview":
    if daily_market.empty:
        st.caption("No daily DSE market summary was available by this date.")
    else:
        last = daily_market.iloc[-1]
        cols = st.columns(5)
        cols[0].metric("DSEX", fmt(last.get("dsex")))
        cols[1].metric("DSES", fmt(last.get("dses")))
        cols[2].metric("DS30", fmt(last.get("ds30")))
        advances = int(number(last.get("advanced")) or 0)
        declines = int(number(last.get("declined")) or 0)
        cols[3].metric("Advanced / declined", f"{advances} / {declines}")
        cols[4].metric("Turnover · BDT mn", fmt(last.get("total_value_mn")))
        st.caption(f"DSE Intelligence market summary · {last['date']} · Retrieved {last['retrieved_on']}")
        index_fields = [field for field in ("dsex", "dses", "ds30", "cdset")
                        if daily_market[field].notna().any()]
        if index_fields:
            st.subheader("Daily DSE index history")
            st.line_chart(daily_market.set_index("date")[index_fields])
        breadth_fields = [field for field in ("advanced", "declined", "total_value_mn")
                          if daily_market[field].notna().any()]
        if breadth_fields:
            st.subheader("Historical market breadth and turnover")
            st.line_chart(daily_market.set_index("date")[breadth_fields])
            st.caption("Daily breadth and turnover history is available from the public feed. Missing DSE index closes are left blank.")

    if not market_listings.empty:
        quote_date = quotes["date"].max() if not quotes.empty else "unavailable"
        st.subheader("Full market coverage")
        st.caption(f"The All DSE Securities page contains all {len(companies)} current listings. "
                   f"Latest available DSE quote snapshot: {quote_date}.")
        movers = market_listings.dropna(subset=["Change · %"])
        if not movers.empty:
            gain_col, loss_col = st.columns(2)
            gain_col.subheader("Top daily advances")
            gain_col.dataframe(movers.sort_values("Change · %", ascending=False)[
                ["Symbol", "Company", "Sector", "Last price · BDT", "Change · %"]].head(10),
                               use_container_width=True, hide_index=True)
            loss_col.subheader("Top daily declines")
            loss_col.dataframe(movers.sort_values("Change · %")
                               [["Symbol", "Company", "Sector", "Last price · BDT", "Change · %"]].head(10),
                               use_container_width=True, hide_index=True)

    if not company_metrics.empty:
        metric_date = company_metrics["available_on"].max()
        current_metrics = company_metrics[company_metrics["available_on"] == metric_date]
        st.subheader("Company fundamentals coverage")
        st.caption(f"Market-wide third-party summary · Retrieved {metric_date}; report year is shown per row.")
        table(current_metrics.sort_values("symbol"), "company_metrics")
    if not market_health.empty:
        health_date = market_health["available_on"].max()
        current_health = market_health[market_health["available_on"] == health_date]
        st.subheader("Published market health flags")
        st.caption("Third-party screening flags. These are not DSE ratings or audited findings.")
        table(current_health.sort_values(["health_score", "symbol"], ascending=[False, True]).head(50),
              "market_health")

    market = as_of(data["market"], cutoff).sort_values("date")
    if not market.empty:
        st.subheader("Bangladesh Bank monthly market history")
        chart = market.set_index("date")[["dsex", "ds30"]].apply(pd.to_numeric, errors="coerce").dropna(axis=1, how="all")
        if not chart.empty:
            st.line_chart(chart)
        table(market, "bangladesh_bank_market")
    st.subheader("Research coverage")
    st.write(f"{len(companies)} DSE-listed securities; daily DSE quotes for {len(quote_symbols)}; "
             f"provider fundamentals for {len(company_metric_symbols)}; issuer financial records for "
             f"{len(financial_symbols)} issuers.")
    st.caption("The full securities directory includes multiple instrument types. Missing filings and ratios stay blank. Financial records are not complete statements for every issuer.")

elif page == "All DSE Securities":
    quote_date = quotes["date"].max() if not quotes.empty else "unavailable"
    quote_count = int(market_listings["Quote date"].notna().sum())
    metrics_count = int(market_listings["Provider report year"].notna().sum())
    health_count = int(market_listings["Provider health score"].notna().sum())
    stats = st.columns(4)
    stats[0].metric("Current DSE listings", len(market_listings))
    stats[1].metric("Securities with quotes", quote_count)
    stats[2].metric("Provider fundamentals", metrics_count)
    stats[3].metric("Provider health flags", health_count)
    st.caption(f"Latest quote date {quote_date}. The directory includes all sectors and instrument types. "
               "Provider metrics and health flags are third-party summaries, not audited statements or DSE ratings.")
    filter_cols = st.columns([1, 1, 2, 1])
    sector_options = ["All"] + sorted(s for s in market_listings["Sector"].dropna().unique() if s)
    category_options = ["All"] + sorted(c for c in market_listings["DSE category"].dropna().unique() if c)
    selected_sector = filter_cols[0].selectbox("DSE sector", sector_options, key="all_market_sector")
    selected_category = filter_cols[1].selectbox("DSE category", category_options, key="all_market_category")
    query = filter_cols[2].text_input("Find symbol or company", key="all_market_search")
    sort_label = filter_cols[3].selectbox("Sort by", ["Symbol", "Market cap", "Daily change", "P/E"], key="all_market_sort")
    visible = market_listings.copy()
    if selected_sector != "All":
        visible = visible[visible["Sector"] == selected_sector]
    if selected_category != "All":
        visible = visible[visible["DSE category"] == selected_category]
    if query:
        visible = visible[visible["Symbol"].str.contains(query, case=False, regex=False) |
                          visible["Company"].str.contains(query, case=False, regex=False)]
    sort_fields = {"Symbol": "Symbol", "Market cap": "Market cap · BDT mn",
                   "Daily change": "Change · %", "P/E": "DSE P/E"}
    sort_field = sort_fields[sort_label]
    visible = visible.sort_values(sort_field, ascending=(sort_label == "Symbol"), na_position="last")
    display_fields = ["Symbol", "Company", "Sector", "DSE category", "Quote date", "Last price · BDT",
                      "Change · %", "Volume", "Market cap · BDT mn", "DSE P/E", "Dividend yield · %",
                      "Provider report year", "Provider EPS", "Provider NAV/share", "Provider ROE · %",
                      "Provider profit · BDT mn", "Provider health score", "Provider health band",
                      "Issuer financial records", "DSE profile", "Quote source", "Quote retrieved",
                      "Provider data available", "Health data available"]
    table(visible[[field for field in display_fields if field in visible.columns]], "all_dse_securities")

elif page == "Company Search":
    query = st.text_input("Search by symbol or company")
    sector = st.selectbox("Sector", ["All"] + sorted(companies["sector"].unique()))
    selected = companies[companies["symbol"].str.contains(query, case=False, regex=False) |
                         companies["name"].str.contains(query, case=False, regex=False)]
    if sector != "All": selected = selected[selected["sector"] == sector]
    table(summary_rows(set(selected["symbol"])), "company_search")
    symbol = picker()
    if symbol:
        show_thesis(symbol)
        current_metrics = company_metrics[company_metrics["symbol"] == symbol].sort_values("available_on")
        if not current_metrics.empty:
            st.subheader("Latest market-wide company metrics")
            st.caption("Third-party summary. Report year and retrieval date are shown; this is not a full statement.")
            table(current_metrics.tail(1).drop(columns=["symbol"]), "company_metrics_" + symbol)
        current_health = market_health[market_health["symbol"] == symbol].sort_values("available_on")
        if not current_health.empty:
            st.subheader("Provider health flags")
            st.caption("A third-party screen, not an official DSE rating.")
            table(current_health.tail(1).drop(columns=["symbol"]), "market_health_" + symbol)
        indicators = market_indicators[market_indicators["symbol"] == symbol]
        if not indicators.empty:
            st.subheader("Annual and interim market indicators")
            st.caption("Source-reported EPS, book value and profit summaries. These do not contain every line of a financial statement.")
            table(indicators.drop(columns=["symbol"]), "company_market_indicators")
        from bdsi.longterm import review
        with st.expander("Long-term company research"):
            for label, text in review(data, symbol, results[symbol], cutoff):
                st.markdown("**" + label + "**")
                st.write(text)
            st.caption("A stable business can still have a volatile share price.")

elif page in WATCH:
    label = WATCH[page]
    selected = [s for s, r in results.items() if label in r["lists"]]
    st.caption("Rule-based research candidates. Review the underlying evidence and missing data.")
    table(summary_rows(set(selected)), "watchlist")
    if selected:
        symbol = st.selectbox("Candidate", selected)
        show_thesis(symbol)
    else:
        st.caption("No companies currently meet this screen.")

elif page == "Financial Statements":
    symbol = picker()
    if symbol:
        show_thesis(symbol)
        current_metrics = company_metrics[company_metrics["symbol"] == symbol].sort_values("available_on")
        if not current_metrics.empty:
            st.subheader("Latest market-wide company metrics")
            st.caption("Third-party summary. Report year and retrieval date are shown; this is not a full statement.")
            table(current_metrics.tail(1).drop(columns=["symbol"]), "company_metrics_" + symbol)
        current_health = market_health[market_health["symbol"] == symbol].sort_values("available_on")
        if not current_health.empty:
            st.subheader("Provider health flags")
            st.caption("A third-party screen, not an official DSE rating.")
            table(current_health.tail(1).drop(columns=["symbol"]), "market_health_" + symbol)
        indicators = market_indicators[market_indicators["symbol"] == symbol]
        st.subheader("Annual and interim market indicators")
        if indicators.empty:
            st.caption("No annual or interim market indicators are available by this date. Company histories are checked in a daily rotation across the available DSE company universe.")
        else:
            indicators = indicators.sort_values(["fiscal_year", "period_end", "period"],
                                                ascending=[False, False, True])
            table(indicators.drop(columns=["symbol"]), "market_indicators")
            st.caption(f"Public DSE-derived feed history; {len(market_indicator_symbols)} symbols currently have archived records. This is a partial archive of reported indicators, not a complete financial statement. Each row retains its source URL and retrieval date.")
        st.subheader("Company financial statements")
        h = results[symbol]["history"]
        if h.empty:
            st.caption("No financial statements available by this date.")
        else:
            st.caption("BDT amounts use the reporting basis shown. Ratios require the underlying figures.")
            chart_fields = [c for c in ["revenue", "net_income", "operating_cash_flow"] if h[c].notna().any()]
            if chart_fields:
                st.line_chart(h.set_index("fiscal_end")[chart_fields] / 1_000_000_000)
                st.caption("Chart amounts in BDT billions.")
            fields = ["fiscal_end", "basis", "revenue", "gross_profit", "operating_profit",
                      "net_income", "eps", "nav_per_share", "operating_cash_flow", "ocf_per_share",
                      "free_cash_flow", "debt_to_equity", "current_ratio", "gross_margin",
                      "operating_margin", "roe", "roa", "payout_ratio", "cash_dividend_per_share",
                      "source_url", "published_on", "available_on", "retrieved_on", "verification"]
            table(h[[c for c in fields if c in h]], "financials")
            price = latest_price(data, symbol, cutoff)
            st.write("Latest recorded close", fmt(price["close"] if price is not None else None, "bdt"))
            if price is not None:
                st.caption(f"Price observation {price['date']} · {price['source_url']}")
            st.write("P/E", fmt(results[symbol].get("pe"), "ratio"))
            st.write("Peer median P/E", fmt(results[symbol].get("peer_pe"), "ratio"))
            st.write("Historical median P/E", fmt(results[symbol].get("historical_pe"), "ratio"))

elif page == "Company Comparison":
    picked = st.multiselect("Choose companies", list(companies["symbol"]), max_selections=6)
    rows = []
    for symbol in picked:
        r = results[symbol]
        h = r["history"]
        last = h.iloc[-1] if not h.empty else {}
        annual = market_indicators[(market_indicators["symbol"] == symbol) &
                                   (market_indicators["period_type"] == "Annual")]
        annual = annual.sort_values("fiscal_year")
        market_last = annual.iloc[-1] if not annual.empty else {}
        rows.append({"Symbol": symbol, "Basis": last.get("basis", "N/A"),
                     "Fiscal end": last.get("fiscal_end", "N/A"), "EPS": last.get("eps"),
                     "Latest market EPS": market_last.get("eps"),
                     "Latest market NAV/share": market_last.get("nav_per_share"),
                     "Latest annual profit · BDT mn": market_last.get("profit_mn"),
                     "Annual P/E at year end": market_last.get("pe_at_year_end"),
                     "P/E": r.get("pe"), "ROE": last.get("roe"),
                     "Current ratio": last.get("current_ratio"), "Risk": r.get("risk")})
    table(pd.DataFrame(rows), "comparison")
    st.caption("Compare reporting dates and accounting bases before interpreting differences.")

elif page == "Risk Analysis":
    symbol = picker()
    if symbol:
        r = results[symbol]
        if "risk" not in r:
            st.caption("Insufficient financial data for a risk score.")
        else:
            st.metric("Screening risk", f"{r['risk']}/100", r["risk_label"])
            st.caption(f"Core data coverage {r['coverage']:.0%}. Missing evidence can understate risk.")
            st.caption("Higher risk scores indicate more screening concerns. Serious warnings have a minimum risk level.")
            table(pd.DataFrame([{"Indicator": k, "Score": v} for k,v in r["scores"].items()]), "risk_scores")
            st.caption("Quality, strength, valuation, governance and reliability increase with strength. "
                       "Market/liquidity risk increases with risk.")
            st.markdown("**Score inputs**")
            driver_rows = [{"Score": group, "Indicator": label, "Normalized points": None if v is None else round(v, 1)}
                           for group, items in r["score_drivers"].items() for label, v in items]
            table(pd.DataFrame(driver_rows), "score_inputs")
            st.markdown("**Risk score calculation**")
            table(pd.DataFrame([{"Component": k, "Points": v} for k,v in r["risk_breakdown"].items()]), "risk_calculation")
            if r["warnings"]:
                table(pd.DataFrame(r["warnings"]), "risk_warnings")
            else: st.caption("No rule triggered. Missing evidence may still conceal risks.")
            show_thesis(symbol)

elif page == "Sector Research":
    sector = st.selectbox("Sector", ["All"] + sorted(companies["sector"].unique()))
    chosen = companies if sector == "All" else companies[companies["sector"] == sector]
    table(summary_rows(set(chosen["symbol"])), "sector_companies")
    sector_data = as_of(data["sectors"], cutoff).sort_values("date")
    if sector != "All": sector_data = sector_data[sector_data["sector"] == sector]
    if not sector_data.empty:
        st.subheader("Reported sector turnover share")
        recent = sector_data[sector_data["date"] == sector_data["date"].max()]
        st.bar_chart(recent.set_index("sector")[["turnover_share_pct"]])
        st.caption("Percentage of market turnover. Sector returns are shown only when supplied.")
        table(sector_data, "sector_history")
    st.caption("The directory includes all current DSE-listed securities. Market summaries are partial, "
               "and issuer financial records are available for a small subset. Turnover share measures activity, not returns.")

elif page == "News and Disclosures":
    disclosures = as_of(data["disclosures"], cutoff).sort_values("date", ascending=False)
    query = st.text_input("Filter releases")
    if query: disclosures = disclosures[disclosures["title"].str.contains(query, case=False, regex=False)]
    table(disclosures, "disclosures")
    st.subheader("Research alerts")
    path = ROOT / "data" / "live" / "alerts.json"
    alerts = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    alerts = [a for a in alerts if a["date"] <= cutoff.isoformat()]
    if alerts: table(pd.DataFrame(alerts), "alerts")
    else: st.caption("No recorded alerts.")
    st.caption("Alerts cover disclosures and changes in fundamentals or risk. Price changes alone do not trigger alerts.")
    st.subheader("Economic indicators")
    economy = as_of(data["economy"], cutoff).sort_values("date", ascending=False)
    table(economy, "economic_indicators")

elif page == "Historical Backtesting":
    signal = st.selectbox("Research signal", ["Quality", "Potential undervaluation", "Turnaround", "Value trap warning"])
    cost = st.number_input("Transaction cost per side (basis points)", min_value=0, max_value=999, value=25)
    if st.button("Run historical test"):
        with st.spinner("Evaluating point-in-time records"):
            test = run_backtest(data, signal, cost, end_date=cutoff.isoformat())
        if test.empty:
            st.caption("No eligible signals have a later price observation in this dataset.")
        else:
            st.metric("Mean net price return", fmt(test["net_price_return"].mean(), "percent"))
            table(test, "backtest")
            st.bar_chart(test["financial_outcome"].value_counts())
    st.warning("Results exclude dividends and corporate actions. Missing and delisted companies can bias results. "
               "Historical tests do not predict future returns.")

elif page == "Saved Research Reports":
    folder = ROOT / "data" / "live" / "reports"
    saved = sorted(folder.glob("*.md")) if folder.exists() else []
    if saved:
        selected = st.selectbox("Scheduled report", [p.name for p in saved])
        text = (folder / selected).read_text(encoding="utf-8")
        st.markdown(text)
        st.download_button("Download saved report", text, file_name=selected)
    else: st.caption("No scheduled reports have been saved.")
    st.subheader("Create a research report")
    symbol = picker()
    if symbol and st.button("Generate report"):
        st.session_state["saved_report"] = research_report(data, symbol, cutoff.isoformat())
    if st.session_state.get("saved_report"):
        text = st.session_state["saved_report"]
        st.markdown(text)
        st.download_button("Download generated report", text, file_name="research-report.md")
    st.caption("Generated reports stay in this session. Download a copy to keep it.")

elif page == "Data Sources and Verification":
    st.markdown("**Official source links**")
    st.markdown("[Dhaka Stock Exchange](https://www.dse.com.bd/) · "
                "[DSE Intelligence API](https://www.stockchartbd.com/developers.php) · "
                "[BSEC releases](https://www.sec.gov.bd/press-release) · "
                "[Bangladesh Bank publications](https://www.bb.org.bd/en/index.php/publication/puball)")
    st.caption("The full securities roster and end-of-day quotes come from DSE. DSE Intelligence provides market-wide "
               "company metrics, provider health flags and daily market summaries, and identifies dsebd.org as its source. "
               "Provider health flags are not official DSE ratings. Bangladesh Bank provides monthly market reports and "
               "economic data. Complete financial statements remain available for a subset. Verify each record's source and dates.")
    choice = st.selectbox("Inspect records", list(SCHEMAS))
    frame = as_of(data[choice], cutoff) if "available_on" in data[choice] else data[choice]
    table(frame, "source_" + choice)
    log = ROOT / "data" / "live" / "runs.jsonl"
    if log.exists():
        st.subheader("Recent update runs")
        events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
        st.json(events[-10:])
    st.caption("Reviewed means transcribed against the cited source. Extracted means awaiting manual review.")
