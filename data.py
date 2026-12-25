"""Read versioned research records. Dates and provenance stay attached to records."""
from pathlib import Path
from datetime import date
import pandas as pd
from .dse_feed import COMPANY_FIELDS, PRICE_FIELDS, QUOTE_FIELDS
from .market_feed import (COMPANY_METRICS_FIELDS, MARKET_DAILY_FIELDS,
                          MARKET_FUNDAMENTALS_FIELDS, MARKET_HEALTH_FIELDS)

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = {
    "companies": COMPANY_FIELDS,
    "quotes": QUOTE_FIELDS,
    "company_metrics": COMPANY_METRICS_FIELDS,
    "market_health": MARKET_HEALTH_FIELDS,
    "financials": ["symbol", "fiscal_end", "basis", "revenue", "gross_profit",
                   "operating_profit", "net_income", "assets", "equity",
                   "current_assets", "current_liabilities", "interest_debt",
                   "interest_expense", "operating_cash_flow", "capex", "shares",
                   "eps", "nav_per_share", "ocf_per_share", "cash_dividend_per_share",
                   "source_url", "published_on", "available_on", "retrieved_on", "verification"],
    "market_fundamentals": MARKET_FUNDAMENTALS_FIELDS,
    "prices": PRICE_FIELDS,
    "market_daily": MARKET_DAILY_FIELDS,
    "market": ["date", "dsex", "ds30", "turnover_bdt_bn", "source_url",
               "published_on", "available_on", "retrieved_on", "verification"],
    "sectors": ["date", "sector", "turnover_share_pct", "sector_return_pct", "source_url",
                "published_on", "available_on", "retrieved_on", "verification"],
    "economy": ["date", "indicator", "value", "unit", "source_url", "published_on",
                "available_on", "retrieved_on", "verification"],
    "evidence": ["symbol", "indicator", "value", "note", "source_url", "published_on",
                 "available_on", "retrieved_on", "verification"],
    "disclosures": ["symbol", "title", "kind", "date", "source_url", "published_on",
                    "available_on", "retrieved_on", "verification"],
}
NUMERIC = (set(SCHEMAS["financials"][3:20]) | {"close", "volume", "dsex", "ds30", "dses", "cdset",
           "turnover_bdt_bn", "turnover_share_pct", "sector_return_pct", "market_cap_mn",
           "profit_mn", "revenue_mn", "pe_at_year_end", "dividend_percent",
           "dividend_yield_percent", "last_price", "change_percent", "pe", "price",
           "price_to_book", "eps_growth_percent", "roe_percent", "health_score",
           "dsex_change", "dsex_change_percent", "dses_change", "dses_change_percent",
           "ds30_change", "ds30_change_percent", "cdset_change", "cdset_change_percent",
           "advanced", "declined", "unchanged", "total_volume", "total_value_mn", "total_trades"})

def load_table(folder: Path, name: str) -> pd.DataFrame:
    path = folder / (name + ".csv")
    if not path.exists():
        return pd.DataFrame(columns=SCHEMAS[name])
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    missing = set(SCHEMAS[name]) - set(frame.columns)
    if missing:
        raise ValueError(f"{path.name}: missing columns {sorted(missing)}")
    for col in set(frame.columns) & NUMERIC:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame

def load_dataset() -> dict:
    """Load the published-source dataset used by the dashboard."""
    folder = ROOT / "data" / "live"
    return {name: load_table(folder, name) for name in SCHEMAS}

def as_of(frame: pd.DataFrame, when: str | date) -> pd.DataFrame:
    if frame.empty or "available_on" not in frame:
        return frame.copy()
    cutoff = pd.Timestamp(when).date().isoformat()
    valid = frame["available_on"].astype(str)
    return frame[(valid != "") & (valid <= cutoff)].copy()

def financial_history(data: dict, symbol: str, when: str | date) -> pd.DataFrame:
    rows = as_of(data["financials"], when)
    rows = rows[rows["symbol"] == symbol]
    if rows.empty:
        return rows
    rows = rows.sort_values(["fiscal_end", "available_on"])
    return rows.drop_duplicates(["fiscal_end", "basis"], keep="last")

def latest_price(data: dict, symbol: str, when: str | date):
    rows = as_of(data["prices"], when)
    cutoff = pd.Timestamp(when).date().isoformat()
    rows = rows[(rows["symbol"] == symbol) & (rows["date"] <= cutoff)]
    return None if rows.empty else rows.sort_values(["date", "available_on"]).iloc[-1]

def number(value):
    try:
        result = float(value)
        return result if pd.notna(result) else None
    except (TypeError, ValueError):
        return None

def ratio(a, b, positive_denominator=True):
    a, b = number(a), number(b)
    if a is None or b is None or b == 0 or (positive_denominator and b < 0):
        return None
    return a / b

def growth(current, previous):
    current, previous = number(current), number(previous)
    if current is None or previous is None or previous <= 0:
        return None
    return (current - previous) / previous

def calculate_history(history: pd.DataFrame) -> pd.DataFrame:
    """Calculate ratios within the same reporting basis; amounts are BDT."""
    if history.empty:
        return history.copy()
    result = []
    for basis, group in history.groupby("basis", sort=False):
        previous = None
        for _, row in group.sort_values("fiscal_end").iterrows():
            item = row.to_dict()
            get = lambda field: row.get(field)
            prior = lambda field: None if previous is None else previous.get(field)
            item["revenue_growth"] = growth(get("revenue"), prior("revenue"))
            item["profit_growth"] = growth(get("net_income"), prior("net_income"))
            item["eps_growth"] = growth(get("eps"), prior("eps"))
            item["gross_margin"] = ratio(get("gross_profit"), get("revenue"))
            item["operating_margin"] = ratio(get("operating_profit"), get("revenue"))
            item["debt_to_equity"] = ratio(get("interest_debt"), get("equity"))
            item["current_ratio"] = ratio(get("current_assets"), get("current_liabilities"))
            item["interest_coverage"] = ratio(get("operating_profit"), get("interest_expense"))
            item["payout_ratio"] = ratio(get("cash_dividend_per_share"), get("eps"))
            ocf, capex = number(get("operating_cash_flow")), number(get("capex"))
            item["free_cash_flow"] = None if ocf is None or capex is None else ocf - capex
            for field, out in (("equity", "roe"), ("assets", "roa")):
                now, before = number(get(field)), number(prior(field))
                average = None if now is None or before is None else (now + before) / 2
                item[out] = ratio(get("net_income"), average)
            result.append(item)
            previous = row
    return pd.DataFrame(result).sort_values("fiscal_end")
