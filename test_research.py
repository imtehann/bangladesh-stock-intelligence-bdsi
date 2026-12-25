import calendar
import math
import pandas as pd
import pytest
from bdsi.data import SCHEMAS, load_dataset, calculate_history, financial_history, growth, ratio
from bdsi.research import analyse
from bdsi.backtest import run_backtest
from bdsi.import_data import validate


@pytest.fixture(scope="module")
def research_data():
    """Build isolated in-memory records for rules tests; never write them to data/live."""
    data = load_dataset()
    profiles = [
        ("TEST_A", "Consumer", [7, 8, 9, 10, 11, 12, 13], 15, 1.9),
        ("TEST_B", "Consumer", [3, 3.2, 3.6, 4, 4.5, 5.1, 6], 6, 1.5),
        ("TEST_C", "Consumer", [6, 6.5, 7, 7.5, 8, 8.5, 9], 18, 1.8),
        ("TEST_D", "Textiles", [-4, -3, -2, -2, -1, -1, 4], 12, 1.3),
        ("TEST_E", "Textiles", [8, 7, 6, 5, 4, 3, 2], 4, .8),
    ]
    additions = {name: [] for name in ("companies", "financials", "prices", "evidence")}
    for symbol, sector, eps_series, multiple, current_ratio in profiles:
        additions["companies"].append(dict(
            symbol=symbol, name="Test fixture", sector=sector, market_category="",
            market_cap_mn="", dse_profile_url="test://company", source_url="test://company",
            verified_on="2026-12-24"))
        for index, eps in enumerate(eps_series):
            year = 2019 + index
            revenue = (90 + 12 * index) * 1_000_000
            if symbol == "TEST_E":
                revenue = (160 - 12 * index) * 1_000_000
            income = eps * 1_000_000
            available = f"{year + 1}-03-31"
            row = dict.fromkeys(SCHEMAS["financials"])
            row.update(
                symbol=symbol, fiscal_end=f"{year}-12-31", basis="standalone",
                revenue=revenue, gross_profit=.4 * revenue, operating_profit=.18 * revenue,
                net_income=income, assets=120_000_000 + 8_000_000 * index,
                equity=70_000_000 + 5_000_000 * index,
                current_assets=current_ratio * 20_000_000, current_liabilities=20_000_000,
                interest_debt=90_000_000 if symbol == "TEST_E" else 20_000_000,
                interest_expense=4_000_000, operating_cash_flow=income * 1.1,
                capex=3_000_000, shares=1_000_000, eps=eps, nav_per_share=70 + 5 * index,
                ocf_per_share=eps * 1.1, cash_dividend_per_share=max(0, eps * .4),
                source_url="test://financials", published_on="", available_on=available,
                retrieved_on=available, verification="reviewed")
            additions["financials"].append(row)
        for year in range(2021, 2027):
            for month in range(1, 13):
                day = f"{year}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}"
                if day > "2026-11-30":
                    continue
                index = min(6, max(0, year - 2020 - (1 if month < 4 else 0)))
                eps = max(1, eps_series[index])
                additions["prices"].append(dict(
                    symbol=symbol, date=day,
                    close=round(eps * multiple * (1 + .025 * math.sin(month)), 2),
                    volume=100_000 + month * 1_000, source_url="test://prices",
                    published_on=day, available_on=day, retrieved_on=day,
                    verification="reviewed"))
        for year in range(2020, 2027):
            day = f"{year}-03-31"
            additions["evidence"].append(dict(
                symbol=symbol, indicator="audit_opinion", value="unqualified",
                note="In-memory rules fixture", source_url="test://evidence",
                published_on=day, available_on=day, retrieved_on=day,
                verification="reviewed"))
    for name, records in additions.items():
        data[name] = pd.concat([data[name], pd.DataFrame(records, columns=data[name].columns)],
                               ignore_index=True)
    return data


def test_ratios_preserve_missing_and_invalid_denominators():
    assert ratio(4, 2) == 2
    assert ratio(4, 0) is None
    assert ratio(4, -2) is None
    assert growth(4, -2) is None
    assert growth(12, 10) == .2


def test_no_future_financials(research_data):
    history = financial_history(research_data, "TEST_A", "2022-04-01")
    assert history["fiscal_end"].max() == "2021-12-31"
    assert all(history["available_on"] <= "2022-04-01")


def test_calculations(research_data):
    history = calculate_history(financial_history(research_data, "TEST_A", "2026-12-24"))
    assert len(history) == 7
    assert history.iloc[-1]["current_ratio"] == pytest.approx(1.9)
    assert history.iloc[-1]["free_cash_flow"] == pytest.approx(13 * 1_000_000 * 1.1 - 3_000_000)
    assert pd.notna(history.iloc[-1]["roe"])


def test_cheap_declining_company_is_flagged(research_data):
    result = analyse(research_data, "TEST_E", "2026-12-24")
    assert "Value trap warning" in result["lists"]
    assert "Potential undervaluation" not in result["lists"]
    assert any(warning["code"] == "profit_decline" for warning in result["warnings"])
    assert result["risk"] >= 50


def test_quality_requires_reviewed_audit(research_data):
    data = {key: frame.copy() for key, frame in research_data.items()}
    data["evidence"] = data["evidence"][data["evidence"]["symbol"] != "TEST_A"]
    assert "Quality" not in analyse(data, "TEST_A", "2026-12-24")["lists"]


def test_adverse_audit_overrides_average(research_data):
    data = {key: frame.copy() for key, frame in research_data.items()}
    data["evidence"].loc[data["evidence"]["symbol"] == "TEST_A", "value"] = "adverse"
    result = analyse(data, "TEST_A", "2026-12-24")
    assert result["risk"] >= 80
    assert result["risk_label"] == "Critical"
    assert "Quality" not in result["lists"]
    assert "Potential undervaluation" not in result["lists"]


def test_missing_data_not_invented():
    data = load_dataset()
    result = analyse(data, "NOT_PRESENT", "2026-12-24")
    assert result["status"] == "Insufficient data"
    assert "risk" not in result


def test_screen_flags(research_data):
    assert "Quality" in analyse(research_data, "TEST_A", "2026-12-24")["lists"]
    assert "Potential undervaluation" in analyse(research_data, "TEST_B", "2026-12-24")["lists"]
    assert "Turnaround" in analyse(research_data, "TEST_D", "2026-12-24")["lists"]


def test_backtest_is_point_in_time_and_cost_sensitive(research_data):
    free = run_backtest(research_data, "Quality", 0)
    paid = run_backtest(research_data, "Quality", 50)
    assert not free.empty
    assert len(free) == len(paid)
    assert (paid["net_price_return"] < free["net_price_return"]).all()
    assert (free["exit_date"] > free["signal_date"]).all()


def test_import_requires_provenance():
    row = dict(symbol="X", date="2025-01-01", close="10", volume="100",
               source_url="", published_on="2025-01-01", available_on="2025-01-01",
               retrieved_on="2025-01-02", verification="reviewed")
    with pytest.raises(ValueError, match="Source"):
        validate("prices", [row], "2026-01-01")
    row["source_url"] = "https://example.org/report"
    validate("prices", [row], "2026-01-01")
    row["available_on"] = "2024-12-31"
    with pytest.raises(ValueError):
        validate("prices", [row], "2026-01-01")
