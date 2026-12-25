"""Transparent research rules. Scores are screening aids, not recommendations."""
from datetime import date
import pandas as pd
from statistics import median
from .data import (as_of, calculate_history, financial_history, latest_price,
                   number, ratio)

def _component(values):
    valid = [max(0, min(100, v)) for v in values if v is not None]
    return round(sum(valid) / len(valid), 1) if valid else None

def _scale(v, low, high):
    v = number(v)
    return None if v is None else 100 * max(0, min(1, (v-low)/(high-low)))

def _sign(v):
    v = number(v)
    return None if v is None else (100 if v > 0 else 0)

def _last_evidence(data, symbol, when):
    rows = as_of(data["evidence"], when)
    rows = rows[rows["symbol"] == symbol].sort_values("available_on")
    return {r["indicator"]: r.to_dict() for _, r in rows.iterrows()}

def _price_pe(data, symbol, when, eps):
    p = latest_price(data, symbol, when)
    if p is None or (pd.Timestamp(when) - pd.Timestamp(p["date"])).days > 45:
        return None
    price = number(p["close"])
    return None if price is None or price <= 0 else ratio(price, eps)

def historical_pe(data, symbol, when, history):
    """One last known price per prior reporting period, with availability checks."""
    if len(history) < 4:
        return None
    prices = as_of(data["prices"], when)
    prices = prices[prices["symbol"] == symbol].sort_values("date")
    h = history.sort_values("fiscal_end").reset_index(drop=True)
    values = []
    for i in range(len(h)-1):
        row, following = h.iloc[i], h.iloc[i+1]
        start, end = row["available_on"], following["available_on"]
        if not start or not end or start >= end:
            continue
        eligible = prices[(prices["date"] >= start) & (prices["date"] < end) &
                          (prices["available_on"] <= prices["date"])]
        if eligible.empty:
            continue
        p = eligible.iloc[-1]
        pe = ratio(p["close"], row["eps"])
        if pe is not None and pe > 0:
            values.append(pe)
    return median(values) if len(values) >= 3 else None

def analyse(data, symbol, when=None, peer_check=True):
    when = when or date.today()
    history = calculate_history(financial_history(data, symbol, when))
    if history.empty:
        return {"symbol": symbol, "status": "Insufficient data", "scores": {},
                "warnings": [], "coverage": 0, "lists": [], "history": history,
                "missing": ["Financial statements"], "positive": [], "negative": [],
                "catalysts": [], "invalidation": [], "confidence": "Low"}
    # Never combine standalone and consolidated figures.
    basis = history.iloc[-1]["basis"]
    history = history[history["basis"] == basis].sort_values("fiscal_end")
    latest = history.iloc[-1]
    prior = history.iloc[-2] if len(history) > 1 else None
    prev2 = history.iloc[-3] if len(history) > 2 else None
    evidence = _last_evidence(data, symbol, when)
    value = lambda key: number(latest.get(key))
    old = lambda key: None if prior is None else number(prior.get(key))
    older = lambda key: None if prev2 is None else number(prev2.get(key))
    ocf = value("operating_cash_flow")
    if ocf is None:
        ocf = value("ocf_per_share")
    pe = _price_pe(data, symbol, when, value("eps"))
    peers = []
    if peer_check and pe is not None:
        company = data["companies"]
        own = company[company["symbol"] == symbol]
        if not own.empty:
            sector = own.iloc[0]["sector"]
            for other in company[(company["sector"] == sector) & (company["symbol"] != symbol)]["symbol"]:
                h = calculate_history(financial_history(data, other, when))
                if h.empty or h.iloc[-1]["basis"] != basis:
                    continue
                p = _price_pe(data, other, when, h.iloc[-1].get("eps"))
                if p is not None:
                    peers.append(p)
    peer_pe = median(peers) if len(peers) >= 2 else None
    own_pe = historical_pe(data, symbol, when, history) if pe is not None else None
    benchmark = peer_pe if peer_pe is not None else own_pe
    discount = None if pe is None or benchmark is None else pe / benchmark
    audit = evidence.get("audit_opinion", {}).get("value", "").lower()
    governance_known = bool(audit and audit != "unknown")
    drivers = {
        "Business quality": [("Revenue growth", _scale(value("revenue_growth"), -.1, .15)),
                             ("Return on equity", _scale(value("roe"), 0, .20)),
                             ("Operating margin", _scale(value("operating_margin"), 0, .25)),
                             ("Positive operating cash flow", _sign(ocf))],
        "Financial strength": [("Current ratio", _scale(value("current_ratio"), .5, 2)),
                             ("Debt to equity", None if value("debt_to_equity") is None else 100-_scale(value("debt_to_equity"), 0, 2)),
                             ("Positive operating cash flow", _sign(ocf)),
                             ("Interest coverage", _scale(value("interest_coverage"), 1, 6))],
    }
    scores = {
        "Business quality": _component([v for _,v in drivers["Business quality"]]),
        "Financial strength": _component([v for _,v in drivers["Financial strength"]]),
        "Valuation": None if discount is None else round(max(0, min(100, 50 + (1-discount)*100)), 1),
        "Governance": None if not governance_known else
            (90 if audit == "unqualified" else 45 if audit == "qualified" else 10),
        "Market/liquidity risk": None,
        "Data reliability": None,
    }
    prices = as_of(data["prices"], when)
    prices = prices[(prices["symbol"] == symbol) & (prices["date"] <= str(when)[:10])].sort_values("date")
    turnover = (prices["close"] * prices["volume"]).dropna() if not prices.empty else []
    if len(turnover) >= 20:
        daily = float(turnover.tail(20).median())
        scores["Market/liquidity risk"] = round(100 - _scale(daily, 0, 5_000_000), 1)
    fields = ["revenue", "net_income", "eps", "assets", "equity", "current_assets",
              "current_liabilities", "interest_debt", "operating_cash_flow",
              "cash_dividend_per_share"]
    coverage = sum(value(f) is not None for f in fields) / len(fields)
    verification = latest.get("verification", "")
    source_ok = verification == "reviewed"
    scores["Data reliability"] = round(100 * coverage * (1 if source_ok else .5), 1)
    drivers["Valuation"] = [("Relative P/E", scores["Valuation"])]
    drivers["Governance"] = [("Reported audit opinion", scores["Governance"])]
    drivers["Market/liquidity risk"] = [("Median traded value over 20 observations", scores["Market/liquidity risk"])]
    drivers["Data reliability"] = [("Coverage and review status", scores["Data reliability"])]
    warnings = []
    def warn(code, weight, message, severe=False):
        warnings.append({"code": code, "weight": weight, "message": message, "severe": severe})
    if ocf is not None and ocf < 0:
        warn("negative_cash", 20, "Latest operating cash flow is negative.")
    if old("revenue") is not None and older("revenue") is not None and value("revenue") is not None:
        if value("revenue") < old("revenue") < older("revenue"):
            warn("revenue_decline", 15, "Revenue declined in two consecutive periods.")
    if old("net_income") is not None and older("net_income") is not None and value("net_income") is not None:
        if value("net_income") < old("net_income") < older("net_income"):
            warn("profit_decline", 20, "Net income declined in two consecutive periods.", True)
    if value("current_ratio") is not None and value("current_ratio") < 1:
        warn("liquidity", 15, "Current liabilities exceed current assets.")
    if value("debt_to_equity") is not None and value("debt_to_equity") > 2:
        warn("debt", 15, "Interest-bearing debt exceeds twice equity.")
    if value("interest_coverage") is not None and value("interest_coverage") < 1:
        warn("interest", 15, "Operating profit does not cover interest expense.")
    if value("payout_ratio") is not None and value("payout_ratio") > 1:
        warn("payout", 10, "Cash dividend exceeds reported earnings per share.")
    if old("shares") and older("shares") and value("shares"):
        if value("shares") > old("shares") > older("shares"):
            warn("dilution", 10, "Share count increased in two consecutive periods.")
    if audit in ("qualified", "adverse", "disclaimer"):
        warn("audit", 30 if audit == "qualified" else 60,
             f"Reported audit opinion: {audit}.", True)
    for key, label in (("late_filing", "Delayed disclosure"), ("regulatory_issue", "Regulatory concern"),
                       ("related_party", "Related-party concern")):
        if evidence.get(key, {}).get("value", "").lower() == "yes":
            warn(key, 20, label + " recorded in cited evidence.", True)
    if len(prices) >= 21:
        last, base = prices.iloc[-1], prices.iloc[-21:-1]
        base_volume = base["volume"].median()
        previous_close = number(base.iloc[-1]["close"])
        if previous_close and base_volume and number(last["close"]) and number(last["volume"]):
            if abs(last["close"]/previous_close-1) > .10 and last["volume"] > 3*base_volume:
                warn("market_anomaly", 10, "Price and volume are unusually high versus recent observations. Check disclosures.")
    risk = min(100, 10 + sum(w["weight"] for w in warnings) + round((1-coverage)*20))
    if any(w["code"] == "audit" and audit in ("adverse", "disclaimer") for w in warnings):
        risk = max(risk, 80)
    elif any(w["severe"] for w in warnings):
        risk = max(risk, 50)
    risk_label = "Low" if risk < 25 else "Moderate" if risk < 50 else "High" if risk < 80 else "Critical"
    enough = len(history) >= 3 and coverage >= .6
    lists = []
    recent_income = [number(v) for v in history.tail(3)["net_income"]]
    recent_cash = [number(r["operating_cash_flow"]) if number(r["operating_cash_flow"]) is not None
                   else number(r["ocf_per_share"]) for _,r in history.tail(3).iterrows()]
    stable = (len(recent_income) == 3 and all(v is not None and v > 0 for v in recent_income)
              and len(recent_cash) == 3 and all(v is not None and v > 0 for v in recent_cash))
    reviewed_audit = audit == "unqualified" and evidence.get("audit_opinion", {}).get("verification") == "reviewed"
    if enough and stable and reviewed_audit and scores["Business quality"] is not None and scores["Financial strength"] is not None:
        if scores["Business quality"] >= 70 and scores["Financial strength"] >= 65 and risk < 50:
            lists.append("Quality")
    improving = value("net_income") is not None and old("net_income") is not None and value("net_income") > old("net_income")
    cash_improving = value("operating_cash_flow") is not None and old("operating_cash_flow") is not None and value("operating_cash_flow") > old("operating_cash_flow")
    if enough and discount is not None and discount < .8 and improving and risk < 50 and not any(w["severe"] for w in warnings):
        lists.append("Potential undervaluation")
    if enough and prior is not None and (old("net_income") is not None and old("net_income") <= 0) and improving:
        lists.append("Turnaround")
    if enough and cash_improving and old("operating_cash_flow") is not None and old("operating_cash_flow") < 0 and "Turnaround" not in lists:
        lists.append("Turnaround")
    if any(w["severe"] for w in warnings) or (discount is not None and discount < .8 and not improving) or risk >= 50:
        lists.append("Value trap warning")
    missing = [f.replace("_", " ") for f in fields if value(f) is None]
    if pe is None: missing.append("Usable price and positive EPS")
    if peer_pe is None: missing.append("At least two comparable peer P/E ratios")
    if not governance_known: missing.append("Audit opinion")
    positive = []
    if improving: positive.append("Net income improved from the prior period.")
    if ocf is not None and ocf > 0: positive.append("Latest operating cash flow is positive.")
    if discount is not None and discount < .8:
        comparison = "sector peer median" if peer_pe is not None else "historical P/E median"
        positive.append(f"P/E is below 80% of the available {comparison}.")
    if "Quality" in lists:
        positive.append("Business quality and financial strength meet the published screening thresholds.")
    if "Turnaround" in lists:
        positive.append("A previously negative financial measure improved in the latest period.")
    if value("current_ratio") is not None and value("current_ratio") >= 1: positive.append("Current assets cover current liabilities.")
    negative = [w["message"] for w in warnings]
    return {"symbol": symbol, "status": "Screened" if enough else "Limited history",
            "scores": scores, "score_drivers": drivers, "risk": risk, "risk_label": risk_label, "warnings": warnings,
            "coverage": coverage, "lists": lists, "history": history, "pe": pe,
            "risk_breakdown": {"Base": 10, "Missing data penalty": round((1-coverage)*20),
                               "Warning points": sum(w["weight"] for w in warnings),
                               "Cap or severity adjustment": risk - 10 - round((1-coverage)*20) - sum(w["weight"] for w in warnings)},
            "peer_pe": peer_pe, "historical_pe": own_pe, "latest": latest.to_dict(), "missing": missing,
            "positive": positive, "negative": negative,
            "catalysts": (["Sustained earnings and cash-flow growth would strengthen the quality case."] if "Quality" in lists else
                           ["Improving earnings could support a reappraisal of the valuation."] if "Potential undervaluation" in lists else
                           ["Another period of positive earnings or cash flow would strengthen the turnaround case."] if "Turnaround" in lists else
                           ["A documented recovery in earnings and cash flow would warrant a fresh review."]),
            "invalidation": ["A sustained decline in earnings or operating cash flow would weaken the case.",
                             "New adverse audit or regulatory evidence would require reassessment."],
            "confidence": "Moderate" if enough and source_ok and len(missing) <= 2 else "Low"}

def research_report(data, symbol, when=None):
    when = when or date.today()
    result = analyse(data, symbol, when)
    names = data["companies"][data["companies"]["symbol"] == symbol]
    name = symbol if names.empty else names.iloc[0]["name"]
    lines = [f"# {name} ({symbol})", f"Research date: {when}",
             f"Status: {result['status']}", f"Confidence: {result['confidence']}",
             f"Lists: {', '.join(result['lists']) or 'None'}"]
    if "risk" in result:
        lines.append(f"Risk: {result['risk']}/100 ({result['risk_label']})")
        lines.append(f"Latest fiscal end: {result['latest']['fiscal_end']}")
        lines.append(f"Source: {result['latest']['source_url']}")
        lines.append(f"Available on: {result['latest']['available_on']}")
        lines.append(f"Verification: {result['latest']['verification']}")
    for title, key in (("Positive evidence", "positive"), ("Negative evidence", "negative"),
                       ("Possible catalysts", "catalysts"), ("What would invalidate the thesis", "invalidation"),
                       ("Missing information", "missing")):
        lines.extend(["", f"## {title}"])
        lines.extend("- " + s for s in result[key] or ["None recorded."])
    from .longterm import review
    lines.extend(["", "## Long-term business review"])
    lines.extend("- " + label + " · " + text for label, text in review(data, symbol, result, when))
    lines.extend(["", "Research only. No trade instruction or return guarantee."])
    return "\n".join(lines)
