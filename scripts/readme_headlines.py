"""Generate the README's findings, image description, or budget example."""

import argparse
import json
import sys
from calendar import month_name
from datetime import date
from decimal import Decimal
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data_report.analysis import MONTHS, SERIES, YEARS, leave_one_year_out, month_extrema
from data_report.budget import DEFAULT_ANNUAL_BUDGET_CAD, allocate_annual_budget, annual_budget_shares
from data_report.publication import release_directory
from data_report.report_facts import (
    EXAMPLE_MONTHLY_BASELINE_CAD,
    monthly_index_lead,
    nominal_sales_leaders,
    profile_extrema,
    scenario_sales,
)
from scripts.package_report import format_months, markdown_table, read_release_analysis


def _rounded_decimal(value, places):
    return Decimal(round(value * 10**places)).scaleb(-places)


def _lead_margin(gap):
    rounded = _rounded_decimal(gap, 2)
    return f"{rounded:.2f}" if rounded else "less than 0.01"


def _render_findings(results, vintage):
    labels = ("Full-service restaurants", "Limited-service eating places")
    monthly = {series: profile_extrema(result.monthly_profile) for series, result in results.items()}
    daily = {series: profile_extrema(result.daily_profile) for series, result in results.items()}
    summary_rows = []
    for series, label in zip(SERIES, labels):
        result = results[series]
        extrema = (
            (monthly[series].low, result.monthly_profile),
            (monthly[series].high, result.monthly_profile),
            (daily[series].low, result.daily_profile),
            (daily[series].high, result.daily_profile),
        )
        entries = [
            f"{format_months(months)} ({_rounded_decimal(profile[months[0]].median, 1):.1f})"
            for months, profile in extrema
        ]
        summary_rows.append((label, *entries))

    limited = results["limited_service"]
    nominal = format_months(nominal_sales_leaders(limited))
    comparison = f"For limited service, the highest median nominal monthly sales occurred in {nominal}."
    lead = monthly_index_lead(limited)
    if lead:
        comparison += (
            f" On the monthly index, {month_name[lead.month]} led {format_months(lead.runners)} "
            f"by {_lead_margin(lead.gap)} points."
        )

    monthly_omissions = {series: leave_one_year_out(result.monthly_index)
                         for series, result in results.items()}
    daily_omissions = {series: leave_one_year_out(result.daily_index)
                       for series, result in results.items()}
    omissions = []
    for year in YEARS:
        annual = month_extrema({month: limited.monthly_index[year, month] for month in MONTHS})
        omissions.append((
            year,
            format_months(annual.high),
            format_months(monthly_omissions["limited_service"][year].high),
            format_months(monthly_omissions["full_service"][year].low),
        ))
    stable_daily = all(
        getattr(daily_omissions[series][year], field) == getattr(daily[series], field)
        for year in YEARS
        for series, field in (("full_service", "low"), ("limited_service", "low"),
                              ("limited_service", "high"))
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
    return "\n\n".join(findings)


def _render_preview(results):
    descriptions = ["Median within-year monthly sales indices with observed ranges for two Ontario restaurant formats."]
    for series in SERIES:
        label = series.replace("_", " ")
        peaks = profile_extrema(results[series].monthly_profile).high
        if len(peaks) == len(MONTHS):
            descriptions.append(f"All months tie for {label}.")
        else:
            descriptions.append(f"The {label.replace(' ', '-')} median peaks in {format_months(peaks)}.")

    lead = monthly_index_lead(results["limited_service"])
    if lead:
        descriptions[-1] = (
            f"The limited-service median peaks in {month_name[lead.month]}, ahead of "
            f"{format_months(lead.runners)} by {_lead_margin(lead.gap)} index points."
        )
    alt = " ".join(descriptions)
    return f"![{alt}](examples/seasonal-profile.png)"


def _render_worked_budget(profile):
    index = profile[2].median
    baseline = EXAMPLE_MONTHLY_BASELINE_CAD
    cents = _rounded_decimal(baseline * index / 100, 2)
    annual_budget = DEFAULT_ANNUAL_BUDGET_CAD
    allocated = allocate_annual_budget(annual_budget_shares(profile), annual_budget)[2]
    return (
        f"For a standalone full-service February stress case, multiply the CAD ${baseline:,} monthly "
        f"baseline by the unrounded February index divided by 100. The index is about "
        f"{_rounded_decimal(index, 9):.9f}. The result is CAD ${cents:,.2f} to the nearest cent "
        f"and CAD ${scenario_sales(index):,} to the nearest dollar. In the default CAD "
        f"${annual_budget:,} fixed annual plan, February receives CAD ${allocated:,} because its "
        "share uses the sum of all 12 median indices as the denominator."
    )


def _marked(name, content):
    return f"<!-- BEGIN RELEASE {name} -->\n\n{content}\n\n<!-- END RELEASE {name} -->"


def render_release_blocks(staged):
    """Recompute all three blocks from one validated set of monthly sales."""
    generation = release_directory(staged)
    results = read_release_analysis(generation)
    metadata = json.loads((generation / "provenance.json").read_text(encoding="utf-8"))
    vintage = date.fromisoformat(metadata["retrieved_on"])
    return {
        "findings": _marked("FINDINGS", _render_findings(results, vintage)),
        "preview": _marked("PREVIEW", _render_preview(results)),
        "worked_budget": _marked("WORKED BUDGET", _render_worked_budget(results["full_service"].monthly_profile)),
    }


def render_headlines(staged):
    """Return the main generated findings block."""
    return render_release_blocks(staged)["findings"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staged", type=Path, help="directory containing the staged report")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--preview", dest="block", action="store_const", const="preview",
                       help="print the image description block")
    group.add_argument("--worked-budget", dest="block", action="store_const", const="worked_budget",
                       help="print the February budget example block")
    parser.set_defaults(block="findings")
    args = parser.parse_args()
    print(render_release_blocks(args.staged)[args.block])


if __name__ == "__main__":
    main()
