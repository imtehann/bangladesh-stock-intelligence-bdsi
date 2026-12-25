"""Public DSE-derived company and price data feed."""
import calendar
import csv
import io
import re
from datetime import date
import requests
from .dse_feed import COMPANY_FIELDS, PRICE_FIELDS

MARKET_DATA_API = "https://www.stockchartbd.com/api/v1.php"
MARKET_FUNDAMENTALS_FIELDS = ["symbol", "period_type", "period", "fiscal_year", "period_end",
                              "eps", "nav_per_share", "profit_mn", "revenue_mn", "pe_at_year_end",
                              "dividend_percent", "dividend_yield_percent", "source_url",
                              "published_on", "available_on", "retrieved_on", "verification"]
COMPANY_METRICS_FIELDS = ["symbol", "company", "sector", "category", "price", "reported_year",
                          "eps", "eps_growth_percent", "nav_per_share", "pe", "price_to_book",
                          "roe_percent", "dividend_percent", "dividend_yield_percent", "profit_mn",
                          "health_score", "health_band", "source_url", "available_on", "retrieved_on",
                          "verification"]
MARKET_HEALTH_FIELDS = ["symbol", "company", "sector", "category", "health_score", "band",
                        "signals_firing", "dse_criteria_firing", "source_url", "available_on",
                        "retrieved_on", "verification"]
MARKET_DAILY_FIELDS = ["date", "dsex", "dsex_change", "dsex_change_percent", "dses",
                       "dses_change", "dses_change_percent", "ds30", "ds30_change",
                       "ds30_change_percent", "cdset", "cdset_change", "cdset_change_percent",
                       "advanced", "declined", "unchanged", "total_volume", "total_value_mn",
                       "total_trades", "source_url", "published_on", "available_on", "retrieved_on",
                       "verification"]

MARKET_EXPORT_API = "https://www.stockchartbd.com/api/export.php"

def fetch_market_api(endpoint, symbol=None, limit=None, session=None):
    """Use normal TLS certificate verification for the read-only public API."""
    params = {"endpoint": endpoint}
    if symbol:
        params["symbol"] = symbol
    if limit is not None:
        params["limit"] = limit
    requester = session or requests
    response = requester.get(MARKET_DATA_API, params=params, timeout=(15, 45),
                             headers={"User-Agent": "BDSI public research data update"})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ValueError("Unexpected public market data response")
    return payload, response.url

def fetch_market_export(export_type, session=None):
    if export_type not in {"fundamentals", "health", "market"}:
        raise ValueError("Unknown market export")
    requester = session or requests
    response = requester.get(MARKET_EXPORT_API, params={"type": export_type}, timeout=(15, 60),
                             headers={"User-Agent": "BDSI public research data update"})
    response.raise_for_status()
    return response.content, response.url


def _read_export(content):
    text = content.decode("utf-8-sig") if isinstance(content, bytes) else str(content)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("Market CSV export has no header")
    return list(reader)


def parse_company_metrics(content, url, retrieved=None):
    retrieved = retrieved or date.today().isoformat()
    rows = []
    for item in _read_export(content):
        symbol = (item.get("symbol") or "").strip()
        year = (item.get("reported_year") or "").strip()
        if not symbol or not year:
            continue
        rows.append(dict(symbol=symbol, company=item.get("company") or "",
                         sector=item.get("sector") or "", category=item.get("category") or "",
                         price=item.get("price"), reported_year=year, eps=item.get("eps"),
                         eps_growth_percent=item.get("eps_growth_pct"),
                         nav_per_share=item.get("nav_per_share"), pe=item.get("pe"),
                         price_to_book=item.get("price_to_book"), roe_percent=item.get("roe_pct"),
                         dividend_percent=item.get("dividend_pct"),
                         dividend_yield_percent=item.get("dividend_yield_pct"),
                         profit_mn=item.get("profit_mn"), health_score=item.get("health_score"),
                         health_band=item.get("health_band") or "", source_url=url,
                         available_on=retrieved, retrieved_on=retrieved, verification="extracted"))
    if len({row["symbol"] for row in rows}) < 350:
        raise ValueError("Market fundamentals export appears incomplete")
    return rows


def parse_market_health(content, url, retrieved=None):
    retrieved = retrieved or date.today().isoformat()
    rows = []
    for item in _read_export(content):
        symbol = (item.get("symbol") or "").strip()
        if not symbol:
            continue
        rows.append(dict(symbol=symbol, company=item.get("company") or "",
                         sector=item.get("sector") or "", category=item.get("category") or "",
                         health_score=item.get("health_score"), band=item.get("band") or "",
                         signals_firing=item.get("signals_firing") or "",
                         dse_criteria_firing=item.get("dse_criteria_firing") or "",
                         source_url=url, available_on=retrieved, retrieved_on=retrieved,
                         verification="extracted"))
    if len({row["symbol"] for row in rows}) < 350:
        raise ValueError("Market health export appears incomplete")
    return rows


def parse_market_daily(payload, url, retrieved=None):
    retrieved = retrieved or date.today().isoformat()
    indices = payload.get("indices")
    breadth = payload.get("breadth")
    if not isinstance(indices, dict) or not isinstance(breadth, dict):
        raise ValueError("Daily market summary is incomplete")
    day = str(payload.get("meta", {}).get("as_of") or breadth.get("date") or "")
    date.fromisoformat(day)
    row = {"date": day, "source_url": url, "published_on": day,
           "available_on": day, "retrieved_on": retrieved, "verification": "extracted"}
    for code, prefix in (("DSEX", "dsex"), ("DSES", "dses"),
                         ("DS30", "ds30"), ("CDSET", "cdset")):
        values = indices.get(code) or {}
        row[prefix] = values.get("close")
        row[prefix + "_change"] = values.get("change")
        row[prefix + "_change_percent"] = values.get("change_percent")
    for field in ("advanced", "declined", "unchanged", "total_volume", "total_value_mn", "total_trades"):
        row[field] = breadth.get(field)
    return row


def parse_market_daily_history(content, url, retrieved=None):
    """Parse the provider's historical daily breadth and turnover CSV."""
    retrieved = retrieved or date.today().isoformat()
    rows = []
    fields = ("advanced", "declined", "unchanged", "total_volume", "total_value_mn", "total_trades")
    for item in _read_export(content):
        day = (item.get("date") or "").strip()
        if not day:
            continue
        date.fromisoformat(day)
        row = {"date": day, "source_url": url, "published_on": day,
               "available_on": day, "retrieved_on": retrieved, "verification": "extracted"}
        for field in fields:
            row[field] = item.get(field)
        rows.append(row)
    if len({row["date"] for row in rows}) < 250:
        raise ValueError("Historical market export appears incomplete")
    return rows

def parse_market_history(payload, url, retrieved=None):
    retrieved = retrieved or date.today().isoformat()
    symbol = payload.get("symbol")
    values = payload.get("history")
    if not symbol or not isinstance(values, list):
        raise ValueError("Unexpected daily price history response")
    rows = []
    for item in values:
        day, close = item.get("date"), item.get("close")
        if not day or close in (None, ""):
            continue
        date.fromisoformat(day)
        rows.append(dict(symbol=symbol, date=day, close=close, volume=item.get("volume"),
                         source_url=url, published_on="", available_on=day,
                         retrieved_on=retrieved, verification="extracted"))
    return rows

def parse_market_fundamentals(payload, url, retrieved=None):
    retrieved = retrieved or date.today().isoformat()
    symbol = payload.get("symbol")
    yearly, interim = payload.get("yearly"), payload.get("interim")
    if not symbol or not isinstance(yearly, list) or not isinstance(interim, list):
        raise ValueError("Unexpected annual/interim indicators response")
    rows = []
    common = dict(symbol=symbol, source_url=url, published_on="", available_on=retrieved,
                  retrieved_on=retrieved, verification="extracted")
    for item in yearly:
        if not item.get("year"):
            continue
        rows.append(dict(period_type="Annual", period="FY" + str(item["year"]),
                         fiscal_year=str(item["year"]), period_end="", eps=item.get("eps"),
                         nav_per_share=item.get("nav_per_share"), profit_mn=item.get("profit_mn"),
                         revenue_mn=None, pe_at_year_end=item.get("pe_at_year_end"),
                         dividend_percent=item.get("dividend_percent"),
                         dividend_yield_percent=item.get("dividend_yield_percent"), **common))
    for item in interim:
        raw_end = str(item.get("ends_on") or "")
        period_end = ""
        fiscal_year = ""
        if re.fullmatch(r"20\d{2}(0[1-9]|1[0-2])", raw_end):
            year, month = int(raw_end[:4]), int(raw_end[4:])
            period_end = date(year, month, calendar.monthrange(year, month)[1]).isoformat()
            fiscal_year = str(year)
        metrics = {"eps": item.get("eps"), "profit_mn": item.get("profit_mn"),
                   "revenue_mn": item.get("revenue_mn")}
        if not period_end or all(value in (None, "") for value in metrics.values()):
            continue
        rows.append(dict(period_type="Interim", period=str(item.get("period") or "Interim"),
                         fiscal_year=fiscal_year, period_end=period_end,
                         eps=item.get("eps"), nav_per_share=None,
                         profit_mn=item.get("profit_mn"), revenue_mn=item.get("revenue_mn"),
                         pe_at_year_end=None, dividend_percent=None,
                         dividend_yield_percent=None, **common))
    return rows
