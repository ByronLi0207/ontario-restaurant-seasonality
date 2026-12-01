"""Generate the README's release findings from a staged report."""

import argparse
import json
import sys
from calendar import month_name
from datetime import date
from decimal import Decimal
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data_report.analysis import SERIES, YEARS
from data_report.report_facts import monthly_index_lead, nominal_sales_leaders, profile_extrema
from scripts.package_report import format_months, markdown_table, read_csv_rows, read_release_analysis


def _read_rank(entry):
    return tuple(int(month) for month in entry.split("|"))


def render_headlines(staged):
    """Use the exported index values and rankings to describe this data vintage."""
    results = read_release_analysis(staged)
    metadata = json.loads((staged / "provenance.json").read_text(encoding="utf-8"))
    vintage = date.fromisoformat(metadata["retrieved_on"])
    profile = {(row["series"], int(row["month"])): row
               for row in read_csv_rows(staged / "seasonal-profile.csv")}
    rankings = {(row["series"], row["basis"], row["comparison"], int(row["year"])): row
                for row in read_csv_rows(staged / "seasonal-ranks.csv")}
    labels = ("Full-service restaurants", "Limited-service eating places")
    monthly = {series: profile_extrema(result.monthly_profile) for series, result in results.items()}
    daily = {series: profile_extrema(result.daily_profile) for series, result in results.items()}
    summary_rows = []
    for series, label in zip(SERIES, labels):
        extrema = (
            (monthly[series].low, "monthly_median"),
            (monthly[series].high, "monthly_median"),
            (daily[series].low, "daily_median"),
            (daily[series].high, "daily_median"),
        )
        entries = [
            f"{format_months(months)} ({Decimal(profile[series, months[0]][field]):.1f})"
            for months, field in extrema
        ]
        summary_rows.append((label, *entries))

    limited = results["limited_service"]
    nominal = format_months(nominal_sales_leaders(limited))
    comparison = f"For limited service, the highest median nominal monthly sales occurred in {nominal}."
    lead = monthly_index_lead(limited)
    if lead:
        margin = float(round(lead.gap, 2))
        comparison += (
            f" On the monthly index, {month_name[lead.month]} led {format_months(lead.runners)} "
            f"by {margin:.2f} points."
        )

    omissions = []
    for year in YEARS:
        annual = rankings["limited_service", "monthly", "single_year", year]["highest_months"]
        limited_peak = rankings["limited_service", "monthly", "omit_year", year]["highest_months"]
        full_low = rankings["full_service", "monthly", "omit_year", year]["lowest_months"]
        omissions.append((year, *(format_months(_read_rank(value)) for value in (annual, limited_peak, full_low))))
    stable_daily = all(
        _read_rank(rankings[series, "daily", "omit_year", year][field]) == extreme
        for year in YEARS
        for series, field, extreme in (
            ("full_service", "lowest_months", daily["full_service"].low),
            ("limited_service", "lowest_months", daily["limited_service"].low),
            ("limited_service", "highest_months", daily["limited_service"].high),
        )
    )

    findings = [
        f"In the release snapshot retrieved on {month_name[vintage.month]} {vintage.day}, {vintage.year}, "
        "each monthly or per-calendar-day median uses one index per study year. "
        "An index of 100 represents the same year's average month or day.",
        markdown_table(("Restaurant format", "Monthly low", "Monthly high",
                "Per-calendar-day low", "Per-calendar-day high"), summary_rows),
        comparison,
        "The omission columns recalculate the monthly medians without the named year.",
        markdown_table(("Year", "Limited-service monthly leader in that year",
                "Limited-service monthly leader without that year",
                "Full-service monthly low without that year"), omissions),
    ]
    if stable_daily:
        findings.append("Both per-calendar-day lows and the limited-service daily high hold when any one year is omitted.")
    return "\n\n".join(["<!-- BEGIN RELEASE FINDINGS -->", *findings, "<!-- END RELEASE FINDINGS -->"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staged", type=Path, help="directory containing the staged report")
    args = parser.parse_args()
    print(render_headlines(args.staged))


if __name__ == "__main__":
    main()
