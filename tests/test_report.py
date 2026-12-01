from pypdf import PdfReader

from data_report.analysis import PERIODS, SERIES, analyze
from data_report.report import write_reports


def _render(tmp_path, monthly_sales, *, alternate_sales=None, publication_counts=None):
    inputs = {
        series: {
            (year, month): (alternate_sales if alternate_sales and year % 2 else monthly_sales)[month - 1]
            for year, month in PERIODS
        }
        for series in SERIES
    }
    write_reports(
        analyze(inputs), {"retrieved_on": "2026-12-01", "publication_symbol_counts": publication_counts},
        tmp_path, tmp_path / "profile.png",
    )
    report = PdfReader(tmp_path / "ontario-restaurant-seasonality.pdf")
    summary = PdfReader(tmp_path / "summary.pdf")
    assert len(report.pages) == 7
    assert len(summary.pages) == 1
    return report, summary


def _text(page):
    return " ".join(page.extract_text().split())


def _link_targets(page):
    actions = [annotation.get_object().get("/A", {}) for annotation in page.get("/Annots", [])]
    return {action["/URI"] for action in actions if "/URI" in action}


def test_flat_series_reports_all_months_instead_of_one_twice(tmp_path):
    report, summary = _render(tmp_path, [90, 110] + [100] * 10,
                              alternate_sales=[110, 90] + [100] * 10)
    assert "All 12 monthly median indices equal 100" in _text(report.pages[0])
    assert "All months" in _text(report.pages[2])
    assert "All 12 monthly median indices equal 100" in _text(summary.pages[0])
    assert "Individual years can still vary." in _text(summary.pages[0])
    assert "card settlement" in _text(summary.pages[0])
    assert "Data retrieved 2026-12-01 (UTC)" in _text(summary.pages[0])
    assert "Publication symbols unknown" in _text(report.pages[5])


def test_tied_extrema_appear_in_cover_table_and_brief(tmp_path):
    report, summary = _render(tmp_path, [90, 90, 100, 100, 100, 100, 110, 110, 100, 100, 100, 100],
                              publication_counts={"p": 2, "r": 1})

    for page in (report.pages[0], report.pages[2], summary.pages[0]):
        assert "January and February" in _text(page)
        assert "July and August" in _text(page)
    assert [report.get_destination_page_number(item) for item in report.outline] == list(range(7))
    assert "Lowest median per-calendar-day index" in _text(report.pages[3])
    assert "Lowest median per-calendar-day index" in _text(summary.pages[0])
    assert "nominal sales" in _text(report.pages[1]).lower()
    assert "individual month stress tests" in _text(report.pages[4])
    assert "sum of all 12" in _text(report.pages[4])
    assert "Preliminary: 2. Revised: 1." in _text(report.pages[5])
    for figure in (1, 2, 3):
        assert f"chart-data.html#figure-{figure}" in _link_targets(report.pages[figure])
    assert "annual-budget.csv" in _link_targets(report.pages[4])


def test_worked_scenario_uses_the_unrounded_index_in_both_pdfs(tmp_path):
    report, summary = _render(tmp_path, [91] + [100] * 11)
    budget_page = _text(report.pages[4])
    one_page = _text(summary.pages[0])

    assert "Median index (rounded)" in budget_page
    assert "Dollar amounts use unrounded indices" in budget_page
    assert "January 91.7 $73,350" in budget_page
    assert "Worked full-service scenario" in one_page
    assert "January" in one_page and "$80,000" in one_page
    assert "CAD $73,350 in nominal sales" in one_page
    assert "card settlement" in one_page
    assert "20% cash and 80% card with a 2% card fee" in one_page
    assert "expected receipts" in one_page.lower()
    assert "CAD $14,670 during the sales month" in one_page
    assert "Assume all card sales settle on day 2 of the next month" in one_page
    assert "CAD $57,506 at card settlement" in one_page
    assert "opening cash and subtract dated outflows" in one_page
