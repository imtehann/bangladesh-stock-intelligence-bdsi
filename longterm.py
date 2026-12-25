"""Long-term business review using only the available reporting history."""
from .data import as_of, number, ratio

def review(data, symbol, result, when):
    h = result.get("history")
    if h is None or h.empty:
        return [("History", "No financial history available.")]
    h = h.sort_values("fiscal_end").tail(5)
    last = h.iloc[-1]
    income = [number(v) for v in h["net_income"]]
    positive = sum(v > 0 for v in income if v is not None)
    known = sum(v is not None for v in income)
    cash = [number(v) for v in h["operating_cash_flow"]]
    if not any(v is not None for v in cash):
        cash = [number(v) for v in h["ocf_per_share"]]
    cash_known = sum(v is not None for v in cash)
    cash_positive = sum(v > 0 for v in cash if v is not None)
    evidence = as_of(data["evidence"], when)
    evidence = evidence[evidence["symbol"] == symbol].sort_values("available_on")
    notes = {r["indicator"]: r for _, r in evidence.iterrows()}
    def note(key):
        if key not in notes:
            return "No reviewed evidence recorded."
        r = notes[key]
        return f"{r['value']} · {r['note']} · {r['source_url']}"
    debt = number(last.get("debt_to_equity"))
    payout = number(last.get("payout_ratio"))
    pe = number(result.get("pe"))
    benchmark = number(result.get("peer_pe")) or number(result.get("historical_pe"))
    return [
        ("Business stability", f"{len(h)} annual observations. Review revenue and margin trends in Financial Statements."),
        ("Earnings consistency", f"Positive net income in {positive} of {known} available periods."),
        ("Cash generation", f"Positive operating cash flow in {cash_positive} of {cash_known} available periods."),
        ("Debt sustainability", "Interest-bearing debt to equity is unavailable." if debt is None else f"Latest debt to equity is {debt:.2f}×."),
        ("Management and governance", note("audit_opinion")),
        ("Competitive position", note("competitive_position")),
        ("Dividend sustainability", "Payout ratio is unavailable." if payout is None else f"Latest cash payout is {payout:.1%} of EPS. Review the multi-year record."),
        ("Valuation context", "Comparable valuation is unavailable." if pe is None or benchmark is None else f"P/E {pe:.2f}× versus benchmark {benchmark:.2f}×."),
    ]
