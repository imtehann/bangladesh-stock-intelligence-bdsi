from pathlib import Path
import csv
import pytest
from bdsi.sources import parse_bsec, find_bb_report, merge_records, read_records, write_records
from bdsi.jobs import run_job

def test_bsec_parser_and_provenance():
    html = '<table><tr><td>December 21, 2026</td><td><a href="https://www.sec.gov.bd/a.pdf">Release</a></td></tr></table>'
    rows = parse_bsec(html, "2026-12-24")
    assert rows[0]["published_on"] == "2026-12-21"
    assert rows[0]["retrieved_on"] == "2026-12-24"
    with pytest.raises(ValueError):
        parse_bsec("<html>empty</html>")

def test_bb_index_parser():
    html = '<table><tr><td>1</td><td>2026-12-09</td><td>Report on Capital Market Development in Bangladesh<a pdf-link="../../../../pub/monthly/capital_market/report.pdf">detail</a></td><td>October 2026</td></tr></table>'
    day, url = find_bb_report(html)
    assert day == "2026-12-09"
    assert url == "https://www.bb.org.bd/pub/monthly/capital_market/report.pdf"

def test_changed_records_are_not_silently_overwritten(tmp_path):
    row = dict(date="2026-10-31", dsex=5417.44, ds30=None, turnover_bdt_bn=92.95,
               source_url="https://example.org/report", published_on="2026-12-09",
               available_on="2026-12-09", retrieved_on="2026-12-24", verification="reviewed")
    write_records(tmp_path, "market", [row])
    result = merge_records(tmp_path, "market", [{**row, "dsex": 1}], ["date"], ["dsex"])
    assert result["changed_needing_review"] == 1
    assert read_records(tmp_path, "market")[0]["dsex"] == "5417.44"

def test_failed_source_preserves_data_and_records_failure(tmp_path):
    class Offline:
        def get(self, url):
            raise TimeoutError()
    marker = tmp_path / "marker.txt"
    marker.write_text("original")
    event = run_job("daily", tmp_path, Offline())
    assert event["results"][0]["status"] == "failed"
    assert marker.read_text() == "original"
    assert (tmp_path / "runs.jsonl").exists()
