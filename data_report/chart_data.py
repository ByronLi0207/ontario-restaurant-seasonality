"""Render text companions for the report's three figures from its exports."""

import csv
import json
from dataclasses import dataclass
from decimal import Decimal
from html import escape
from pathlib import Path


_ATTRIBUTION = (
    "Adapted from Statistics Canada, Monthly survey of food services and drinking places, "
    "Table 21-10-0019-01, January 2022 to December 2025. "
    "This does not constitute an endorsement by Statistics Canada of this product."
)


@dataclass(frozen=True)
class _Chart:
    name: str
    description: str
    headers: tuple[str, ...]
    rows: list[list[str]]


def _rows(path, period_column):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return {
            (row[period_column], row["series"]): row
            for row in csv.DictReader(file)
        }


def _chart_data(generation):
    monthly = _rows(generation / "monthly-sales.csv", "reference_month")
    profile = _rows(generation / "seasonal-profile.csv", "month")
    provenance = json.loads((generation / "provenance.json").read_text(encoding="utf-8"))
    series = ("full_service", "limited_service")
    months = sorted({month for month, _ in profile})
    january_2022 = Decimal(monthly["2022-01", "full_service"]["monthly_index"])
    introduction = (
        "Text and tables for the three charts in the full report. "
        f"Data retrieved {provenance['retrieved_on']} (UTC)."
    )
    return introduction, [
        _Chart(
            "Nominal monthly sales",
            "Two lines track unadjusted monthly sales in current Canadian dollars "
            "for full-service and limited-service restaurants in Ontario.",
            ("Month", "Full-service (CAD millions)", "Limited-service (CAD millions)"),
            [
                [period, *(f"{Decimal(monthly[period, name]['receipts_cad_thousands']) / 1000:.3f}"
                            for name in series)]
                for period in sorted({period for period, _ in monthly})
            ],
        ),
        _Chart(
            "Monthly index medians and ranges",
            "For each year, the monthly index compares sales with that year's average month (100). "
            "The lines show four-year medians for each calendar month. The bands show the "
            "observed minimum and maximum. The full-service January 2022 observation "
            f"was {january_2022:.1f} index points.",
            (
                "Month", "Full-service median", "Full-service minimum", "Full-service maximum",
                "Limited-service median", "Limited-service minimum", "Limited-service maximum",
            ),
            [
                [month, *(profile[month, name][measure] for name in series
                           for measure in ("monthly_median", "monthly_min", "monthly_max"))]
                for month in months
            ],
        ),
        _Chart(
            "Monthly and per-calendar-day median indices",
            "Each restaurant format has a monthly-index line and a per-calendar-day-index line. "
            "The per-calendar-day index first divides sales by the number of days in the month "
            "and compares the result with that year's average calendar day (100).",
            (
                "Month", "Full-service monthly", "Full-service per day",
                "Limited-service monthly", "Limited-service per day",
            ),
            [
                [month, *(profile[month, name][measure] for name in series
                           for measure in ("monthly_median", "daily_median"))]
                for month in months
            ],
        ),
    ]


def render_chart_data(generation: Path) -> str:
    """Render the GitHub-readable Markdown companion."""
    introduction, charts = _chart_data(generation)
    lines = ["# Chart data", "", introduction, ""]
    for number, chart in enumerate(charts, 1):
        lines.extend([
            f"## Figure {number}. {chart.name}", "", chart.description, "",
            "| " + " | ".join(chart.headers) + " |",
            "| " + " | ".join("---" for _ in chart.headers) + " |",
            *("| " + " | ".join(row) + " |" for row in chart.rows),
            "",
        ])
    lines.extend([
        "Machine-readable data are in [monthly-sales.csv](monthly-sales.csv) "
        "and [seasonal-profile.csv](seasonal-profile.csv).",
        "",
        _ATTRIBUTION,
        "",
    ])
    return "\n".join(lines)


def render_chart_html(generation: Path) -> str:
    """Render local, navigable HTML for the figure links in the PDF report."""
    introduction, charts = _chart_data(generation)
    lines = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>Chart data | Ontario restaurant sales seasonality</title>",
        "<style>",
        "body { color: #122334; background: #fff; font: 1rem/1.5 system-ui, sans-serif; }",
        "main { margin: 2rem auto; max-width: 70rem; padding: 0 1rem; }",
        "a { color: #194985; }",
        "a:focus-visible, .table-scroll:focus-visible { outline: 3px solid #194985; }",
        "section { margin: 2rem 0; }",
        ".table-scroll { overflow-x: auto; }",
        "table { border-collapse: collapse; min-width: 30rem; width: 100%; }",
        "caption { padding-bottom: .5rem; text-align: left; }",
        "th, td { border: 1px solid #8a9aaa; padding: .35rem .5rem; text-align: right; }",
        "th:first-child { text-align: left; }",
        "thead { background: #edf2f7; }",
        "tbody tr:nth-child(even) { background: #f4f6f8; }",
        "</style>",
        "</head>",
        "<body><main>",
        "<h1>Chart data</h1>",
        f"<p>{escape(introduction)}</p>",
        '<nav aria-label="Figures"><ul>',
        *(f'<li><a href="#figure-{number}">{escape(chart.name)}</a></li>'
          for number, chart in enumerate(charts, 1)),
        "</ul></nav>",
    ]
    for number, chart in enumerate(charts, 1):
        lines.extend([
            f'<section id="figure-{number}">',
            f'<h2 id="figure-{number}-heading">Figure {number}. {escape(chart.name)}</h2>',
            f'<div class="table-scroll" role="region" tabindex="0" aria-labelledby="figure-{number}-heading">',
            "<table>",
            f"<caption>{escape(chart.description)}</caption>",
            "<thead><tr>",
            *(f'<th scope="col">{escape(header)}</th>' for header in chart.headers),
            "</tr></thead>",
            "<tbody>",
        ])
        for period, *values in chart.rows:
            lines.extend([
                f'<tr><th scope="row">{escape(period)}</th>',
                *(f"<td>{escape(value)}</td>" for value in values),
                "</tr>",
            ])
        lines.extend(["</tbody>", "</table>", "</div>", "</section>"])
    lines.extend([f"<p>{escape(_ATTRIBUTION)}</p>", "</main></body>", "</html>", ""])
    return "\n".join(lines)
