from pypdf import PdfReader

from data_report.analysis import PERIODS, SERIES, analyze
from data_report.report import write_reports


def _render(tmp_path, monthly_sales):
    inputs = {
        series: {(year, month): monthly_sales[month - 1] for year, month in PERIODS}
        for series in SERIES
    }
    write_reports(
        analyze(inputs), {"retrieved_on": "2026-12-01"},
        tmp_path, tmp_path / "profile.png",
    )
    report = PdfReader(tmp_path / "ontario-restaurant-seasonality.pdf")
    summary = PdfReader(tmp_path / "summary.pdf")
    assert len(report.pages) == 7
    assert len(summary.pages) == 1
    return report, summary


def _text(page):
    return " ".join(page.extract_text().split())


def test_flat_series_reports_all_months_instead_of_one_twice(tmp_path):
    report, summary = _render(tmp_path, [100] * 12)
    assert "All 12 months share the same monthly index" in _text(report.pages[0])
    assert "All months" in _text(report.pages[2])
    assert "All 12 months were at the yearly monthly average" in _text(summary.pages[0])
    assert "card settlement" in _text(summary.pages[0])


def test_tied_extrema_appear_in_cover_table_and_brief(tmp_path):
    report, summary = _render(tmp_path, [90, 90, 100, 100, 100, 100, 110, 110, 100, 100, 100, 100])

    for page in (report.pages[0], report.pages[2], summary.pages[0]):
        assert "January and February" in _text(page)
        assert "July and August" in _text(page)
    assert [report.get_destination_page_number(item) for item in report.outline] == list(range(7))
    assert "January" in _text(report.pages[3])
    assert "nominal sales" in _text(report.pages[1]).lower()
