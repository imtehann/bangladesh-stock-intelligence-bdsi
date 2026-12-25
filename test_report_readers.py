import pytest
import bdsi.sources as sources

def test_square_archive_uses_latest_report():
    html = '<table><tr><td>The Annual Report 2024-25</td><td><a href="downloads/old.pdf">Download</a></td></tr><tr><td>The Annual Report 2025-26</td><td><a href="downloads/new.pdf">Download</a></td></tr></table>'
    assert sources.find_square_report(html).endswith("/downloads/new.pdf")

def test_square_table_reader(monkeypatch):
    text = """Business Results: 2025-2026 2024-2025 2023-2024 2022-2023 2021-2022
Net Revenue 100 90 80 70 60
Gross Profit 50 45 40 35 30
Net Profit (After Tax) 20 19 18 17 16
Net Assets Value (NAV) 80 70 60 50 40
Total Assets 100 90 80 70 60
Current Assets 40 38 36 34 32
Current Liabilities 10 9 8 7 6
No. of Shares Outstanding 10 10 10 10 10
EPS - Standalone 2 1.9 1.8 1.7 1.6
Net Assets Value (NAV) per Share 8 7 6 5 4
Net Operating Cash Flow per Share 3 3 3 3 3
Dividend (Cash) 10% 10% 10% 10% 10%
Face Value per Share 10 10 10 10 10
Figures in '000"""
    class Page:
        def extract_text(self): return text
    class Reader:
        pages = [Page()]
    monkeypatch.setattr(sources, "PdfReader", lambda _: Reader())
    rows = sources.parse_square(b"", "2026-12-24", "https://example.org/report.pdf")
    assert len(rows) == 5
    assert rows[0]["fiscal_end"] == "2026-06-30"
    assert rows[0]["revenue"] == 100000
    assert rows[0]["cash_dividend_per_share"] == 1
    assert rows[0]["verification"] == "extracted"

def test_economy_reader(monkeypatch):
    text = "Major Economic Indicators: Monthly Update (November 2026). In November 2026 the policy repo rate at 9.50 percent. Headline inflation eased to 7.97 percent in November 2026."
    class Page:
        def extract_text(self): return text
    class Reader:
        pages = [Page()]
    monkeypatch.setattr(sources, "PdfReader", lambda _: Reader())
    rows = sources.parse_economy(b"", "https://example.org/report.pdf", "2026-12-23", "2026-12-24")
    assert rows[0]["value"] == 7.97
    assert rows[1]["value"] == 9.5
