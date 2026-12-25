from streamlit.testing.v1 import AppTest
from bdsi.data import ROOT

PAGES = ["Market Overview", "Company Search", "Quality Watchlist", "Potential Undervaluation",
         "Turnaround Candidates", "Value Trap Warnings", "Financial Statements", "Company Comparison",
         "Risk Analysis", "Sector Research", "News and Disclosures", "Historical Backtesting",
         "Saved Research Reports", "Data Sources and Verification"]

def test_dashboard_pages():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    for page in PAGES:
        app.sidebar.selectbox[0].select(page).run()
        assert not app.exception, f"{page}: {app.exception}"
