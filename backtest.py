"""Point-in-time screening tests with explicit cost and coverage limitations."""
from datetime import date, timedelta
import pandas as pd
from .data import as_of, financial_history, latest_price, number
from .research import analyse

def run_backtest(data, signal="Quality", cost_bps=25, horizon_months=12, end_date=None):
    if cost_bps < 0 or cost_bps >= 10000 or horizon_months < 1:
        raise ValueError("Invalid test settings")
    end_date = end_date or date.today().isoformat()
    prices = as_of(data["prices"], end_date)
    prices = prices[prices["date"] <= str(end_date)[:10]]
    if prices.empty:
        return pd.DataFrame()
    results = []
    for symbol, rows in prices.groupby("symbol"):
        rows = rows.sort_values("date").drop_duplicates("date")
        # One observation per calendar year, using the first available price.
        chosen_years = set()
        for _, entry in rows.iterrows():
            day = entry["date"]
            year = day[:4]
            if year in chosen_years:
                continue
            chosen_years.add(year)
            known_price = latest_price(data, symbol, day)
            if known_price is None or known_price["date"] != day:
                continue
            p0 = number(entry["close"])
            if not p0 or p0 <= 0:
                continue
            screening = analyse(data, symbol, day)
            if signal not in screening["lists"]:
                continue
            target = pd.Timestamp(day) + pd.DateOffset(months=horizon_months)
            future = rows[(rows["date"] >= target.date().isoformat()) &
                          (rows["date"] <= (target.date() + timedelta(days=40)).isoformat())]
            if future.empty:
                continue
            exit_row = future.iloc[0]
            p1 = number(exit_row["close"])
            if p1 is None or p1 <= 0:
                continue
            h0 = financial_history(data, symbol, day)
            h1 = financial_history(data, symbol, exit_row["date"])
            outcome = "Unavailable"
            if not h0.empty and not h1.empty:
                base = h0.sort_values("fiscal_end").iloc[-1]
                later = h1[(h1["basis"] == base["basis"]) & (h1["fiscal_end"] > base["fiscal_end"])]
                if not later.empty:
                    new = later.sort_values("fiscal_end").iloc[-1]
                    a, b = number(base["net_income"]), number(new["net_income"])
                    if a is not None and b is not None:
                        outcome = "Improved" if b > a else "Deteriorated" if b < a else "Unchanged"
            cost = cost_bps / 10000
            results.append(dict(symbol=symbol, signal_date=day, exit_date=exit_row["date"],
                                entry=p0, exit=p1, net_price_return=p1*(1-cost)/(p0*(1+cost))-1,
                                financial_outcome=outcome))
    return pd.DataFrame(results)
