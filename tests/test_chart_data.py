import json
from codecs import BOM_UTF8
from pathlib import Path
from shutil import copyfile

from data_report.chart_data import render_chart_html


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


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
