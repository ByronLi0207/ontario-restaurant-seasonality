from pathlib import Path

from pypdf import PdfReader

from data_report.analysis import PERIODS, SERIES, analyze
from data_report.report import write_reports
from scripts.package_report import render_report_markdown


def _render(tmp_path, monthly_sales, *, alternate_sales=None, limited_sales=None,
            publication_counts=None):
    inputs = {
        series: {
            (year, month): (
                limited_sales if series == "limited_service" and limited_sales else
                alternate_sales if alternate_sales and year % 2 else monthly_sales
            )[month - 1]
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
    assert "Mar 1 Rent -$16,000 $3,360 -$16,000 $1,760" in _text(summary.pages[0])
    assert "Mar 2 February card settlement (net) +$62,720 $66,080 +$56,448 $58,208" in _text(
        summary.pages[0]
    )
    assert "The lowest downside balance is $1,760 on Mar 1." in _text(summary.pages[0])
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
    report, summary = _render(tmp_path, [100, 91] + [100] * 10)
    budget_page = _text(report.pages[4])
    one_page = _text(summary.pages[0])

    assert "Median index (rounded)" in budget_page
    assert "Dollar amounts use unrounded indices" in budget_page
    assert "February 91.7 $73,350" in budget_page
    assert "Worked full-service scenario" in one_page
    assert "February" in one_page and "$80,000" in one_page
    assert "CAD $73,350 in nominal sales" in one_page
    assert "20% cash and 80% card with a 2% card fee" in one_page
    assert "Feb 1 Opening cash $12,000 $12,000" in one_page
    assert "Feb 2 January card settlement (net) +$31,360 $43,360 +$31,360 $43,360" in one_page
    assert "Feb 15 Payroll -$25,000 $18,360 -$25,000 $18,360" in one_page
    assert "Feb 22 Supplier payment -$15,000 $3,360 -$15,000 $3,360" in one_page
    assert "Feb 28 February cash collections +$14,670 $18,030 +$14,670 $18,030" in one_page
    assert "Mar 2 February card settlement (net) +$57,506 $59,536 +$57,506 $59,536" in one_page


def test_browser_report_shows_the_near_tie_and_links_the_chart_tables():
    examples = Path(__file__).resolve().parents[1] / "examples"
    report = render_report_markdown(examples)

    assert "![Monthly median index lines and observed ranges" in report
    assert "](seasonal-profile.png)" in report
    assert "](chart-data.md#figure-2-monthly-index-medians-and-ranges)" in report
    assert "It led July by 0.24 index points." in report
    assert "| Period | July index | August index |" in report
    assert "| 2022 | 109.814457 | 108.625426 |" in report
    assert "| 2023 | 108.310033 | 107.535068 |" in report
    assert "| 2024 | 107.780586 | 108.118891 |" in report
    assert "| 2025 | 107.757265 | 108.449013 |" in report
    assert "| Four-year median | 108.045310 | 108.283952 |" in report
    assert "| February | 82.8 | $66,212 | $58,187 to $71,804 |" in report
    assert "no calibrated coverage for future sales" in report
    assert "January 2022 drop" in report


def test_many_tied_months_keep_the_brief_attribution_above_the_footer(tmp_path):
    _, summary = _render(tmp_path, [90] * 10 + [110, 110],
                         limited_sales=[90] * 10 + [110, 120])
    page = summary.pages[0]
    assert "Jan, Feb, Mar, Apr, May, Jun, Jul, Aug, Sep, Oct" in _text(page)
    attribution_positions = [
        float(annotation.get_object()["/Rect"][1])
        for annotation in page["/Annots"]
        if annotation.get_object().get("/A", {}).get("/URI") == "https://doi.org/10.25318/2110001901-eng"
    ]
    footer_y = float(page.mediabox.height) - 739
    assert attribution_positions
    assert min(attribution_positions) > footer_y + 6
