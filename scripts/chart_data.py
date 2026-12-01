"""Build the Markdown chart companion from a completed report generation."""

import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path


def _rows(path, period_column):
    with path.open(encoding="utf-8", newline="") as file:
        return {
            (row[period_column], row["series"]): row
            for row in csv.DictReader(file)
        }


def _table(headers, rows):
    return [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
        *("| " + " | ".join(row) + " |" for row in rows),
    ]


def render_chart_data(generation):
    monthly = _rows(generation / "monthly-sales.csv", "reference_month")
    profile = _rows(generation / "seasonal-profile.csv", "month")
    provenance = json.loads((generation / "provenance.json").read_text(encoding="utf-8"))
    series = ("full_service", "limited_service")
    months = sorted({month for month, _ in profile})

    nominal_rows = [
        [period, *(f"{Decimal(monthly[period, name]['receipts_cad_thousands']) / 1000:.3f}"
                    for name in series)]
        for period in sorted({period for period, _ in monthly})
    ]
    profile_rows = [
        [month, *(profile[month, name][measure] for name in series
                   for measure in ("monthly_median", "monthly_min", "monthly_max"))]
        for month in months
    ]
    comparison_rows = [
        [month, *(profile[month, name][measure] for name in series
                   for measure in ("monthly_median", "daily_median"))]
        for month in months
    ]

    january_2022 = Decimal(monthly["2022-01", "full_service"]["monthly_index"])
    return "\n".join([
        "# Chart data",
        "",
        "Text and tables for the three charts in the full report. "
        f"Data retrieved {provenance['retrieved_on']} (UTC).",
        "",
        "## Figure 1. Nominal monthly sales",
        "",
        "Two lines track unadjusted monthly sales in current Canadian dollars "
        "for full-service and limited-service restaurants in Ontario.",
        "",
        *_table(("Month", "Full-service (CAD millions)", "Limited-service (CAD millions)"), nominal_rows),
        "",
        "## Figure 2. Monthly index medians and ranges",
        "",
        "For each year, the monthly index compares sales with that year's average month (100). "
        "The lines show four-year medians for each calendar month. The bands show the "
        "observed minimum and maximum. The full-service January 2022 observation "
        f"was {january_2022:.1f} index points.",
        "",
        *_table(("Month", "Full-service median", "Full-service minimum", "Full-service maximum",
                 "Limited-service median", "Limited-service minimum", "Limited-service maximum"), profile_rows),
        "",
        "## Figure 3. Monthly and per-calendar-day median indices",
        "",
        "Each restaurant format has a monthly-index line and a per-calendar-day-index line. "
        "The per-calendar-day index first divides sales by the number of days in the month "
        "and compares the result with that year's average calendar day (100).",
        "",
        *_table(("Month", "Full-service monthly", "Full-service per day",
                 "Limited-service monthly", "Limited-service per day"), comparison_rows),
        "",
        "Machine-readable data are in [monthly-sales.csv](monthly-sales.csv) "
        "and [seasonal-profile.csv](seasonal-profile.csv).",
        "",
        "Adapted from Statistics Canada, Monthly survey of food services and drinking places, "
        "Table 21-10-0019-01, January 2022 to December 2025. "
        "This does not constitute an endorsement by Statistics Canada of this product.",
        "",
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_root", type=Path, help="report directory containing latest.json")
    args = parser.parse_args()
    pointer = json.loads((args.output_root / "latest.json").read_text(encoding="utf-8"))
    generation = args.output_root / pointer["generation"]
    Path("examples/chart-data.md").write_text(render_chart_data(generation), encoding="utf-8")


if __name__ == "__main__":
    main()
