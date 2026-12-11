import json
from codecs import BOM_UTF8
from pathlib import Path
from shutil import copyfile

from pypdf import PdfReader

from data_report.analysis import PERIODS, SERIES, analyze
from data_report.chart_data import render_chart_html
from data_report.report import write_reports
from scripts.package_report import render_report_markdown


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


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
    assert "Data retrieved 2026-12-01 (UTC)" in _text(summary.pages[0])
    assert "Publication symbols unknown" in _text(report.pages[5])


def test_tied_extrema_appear_in_cover_table_and_brief(tmp_path):
    report, summary = _render(tmp_path, [90, 90, 100, 100, 100, 100, 110, 110, 100, 100, 100, 100],
                              publication_counts={"p": 2, "r": 1})

    for page in (report.pages[0], report.pages[2], summary.pages[0]):
        assert "January and February" in _text(page)
        assert "July and August" in _text(page)
    source = "Source: Statistics Canada, Table 21-10-0019-01."
    for number, page in enumerate(report.pages, 1):
        assert _text(page).endswith(f"{source} {number} / 7")
    assert _text(summary.pages[0]).endswith(f"{source} 1 / 1")
    assert [report.get_destination_page_number(item) for item in report.outline] == list(range(7))
    assert "Lowest median per-calendar-day index" in _text(report.pages[3])
    assert "Lowest median per-calendar-day index" in _text(summary.pages[0])
    assert "nominal sales" in _text(report.pages[1]).lower()
    assert "sum of all 12" in _text(report.pages[4])
    assert "Preliminary: 2. Revised: 1." in _text(report.pages[5])
    for figure in (1, 2, 3):
        assert f"chart-data.html#figure-{figure}" in _link_targets(report.pages[figure])


def test_only_the_report_budget_page_shows_the_worked_scenario(tmp_path):
    report, summary = _render(tmp_path, [100, 91] + [100] * 10)
    budget_page = _text(report.pages[4])

    assert "$80,000" in budget_page
    assert "February 91.7 $73,350" in budget_page
    assert "$80,000" not in _text(summary.pages[0])
    assert all("$80,000" not in _text(page) for index, page in enumerate(report.pages) if index != 4)


def test_browser_report_shows_the_near_tie_and_links_the_chart_tables():
    report = render_report_markdown(EXAMPLES)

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


def test_chart_html_uses_stable_figure_anchors_and_table_headers():
    html = render_chart_html(EXAMPLES)

    assert '<html lang="en">' in html
    for figure in (1, 2, 3):
        assert f'<section id="figure-{figure}">' in html
    assert html.count("<table>") == html.count("<caption>") == 3
    assert '<th scope="col">Month</th>' in html
    assert '<th scope="row">2022-01</th>' in html
    assert "<td>468.934</td>" in html
    assert "<td>108.283952</td>" in html
    assert "<td>107.014371</td>" in html
    assert "<script" not in html


def test_chart_html_escapes_text_from_generation(tmp_path):
    for name in ("monthly-sales.csv", "seasonal-profile.csv"):
        copyfile(EXAMPLES / name, tmp_path / name)
    provenance = {"retrieved_on": '<img src="unexpected">'}
    (tmp_path / "provenance.json").write_text(json.dumps(provenance), encoding="utf-8")

    html = render_chart_html(tmp_path)

    assert "&lt;img src=&quot;unexpected&quot;&gt;" in html
    assert "<img" not in html


def test_chart_html_accepts_utf8_bom_in_csv(tmp_path):
    for name in ("monthly-sales.csv", "seasonal-profile.csv"):
        (tmp_path / name).write_bytes(BOM_UTF8 + (EXAMPLES / name).read_bytes())
    copyfile(EXAMPLES / "provenance.json", tmp_path / "provenance.json")

    assert render_chart_html(tmp_path) == render_chart_html(EXAMPLES)
