"""Stage a complete report generation for browser reading and offline use."""

import argparse
import csv
import json
import sys
from calendar import month_name
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from statistics import median
from zipfile import ZipFile, ZipInfo

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data_report.analysis import SERIES, YEARS, analyze, leave_one_year_out, rolling_share_holdouts
from data_report.chart_data import render_chart_data
from data_report.publication import generation_from_latest, stage_generation
from data_report.report_facts import (
    ATTRIBUTION,
    EXAMPLE_MONTHLY_BASELINE_CAD,
    OBSERVED_RANGE_CAVEAT,
    WITHIN_YEAR_CAVEAT,
    monthly_index_lead,
    nominal_sales_leaders,
    profile_extrema,
    stress_cases,
)


LABELS = {"full_service": "Full-service", "limited_service": "Limited-service"}
COPY_FILES = (
    "pdf/ontario-restaurant-seasonality.pdf", "pdf/summary.pdf", "pdf/chart-data.html",
    "seasonal-profile.png", "monthly-sales.csv", "seasonal-profile.csv", "seasonal-ranks.csv",
    "annual-budget.csv", "provenance.json",
)
EXAMPLE_FILE_NAMES = tuple(Path(name).name for name in COPY_FILES) + (
    "report.md", "chart-data.md", "report-bundle.zip",
)


def read_csv_rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def markdown_table(headers, rows):
    return "\n".join([
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
        *("| " + " | ".join(map(str, row)) + " |" for row in rows),
    ])


def _decimal(value, places=1):
    return f"{float(round(value, places)):.{places}f}"


def format_months(months):
    return ", ".join(month_name[month] for month in months)


def read_release_analysis(generation):
    """Recompute exact rankings from the generated nominal monthly sales."""
    sales = {name: {} for name in SERIES}
    for row in read_csv_rows(generation / "monthly-sales.csv"):
        period = tuple(map(int, row["reference_month"].split("-")))
        sales[row["series"]][period] = int(row["receipts_cad_thousands"])
    return analyze(sales)


def render_report_markdown(generation):
    """Render a seven-section, GitHub-readable report using the exact input values."""
    results = read_release_analysis(generation)
    provenance = json.loads((generation / "provenance.json").read_text(encoding="utf-8"))
    annual_budget = int(read_csv_rows(generation / "annual-budget.csv")[0]["annual_budget_cad"])
    full, limited = (results[name] for name in SERIES)

    monthly_rows, daily_rows = [], []
    for name in SERIES:
        for rows, profile in ((monthly_rows, results[name].monthly_profile),
                              (daily_rows, results[name].daily_profile)):
            ranks = profile_extrema(profile)
            low, high = profile[ranks.low[0]].median, profile[ranks.high[0]].median
            rows.append((LABELS[name], format_months(ranks.low), _decimal(low),
                         format_months(ranks.high), _decimal(high), _decimal(high - low)))

    raw_high = nominal_sales_leaders(limited)
    monthly_high = profile_extrema(limited.monthly_profile).high
    narrow_lead = ""
    annual_leaders_table = ""
    lead = monthly_index_lead(limited)
    if lead:
        narrow_lead = f" It led {format_months(lead.runners)} by {_decimal(lead.gap, 2)} index points."
        if len(lead.runners) == 1:
            months = sorted((lead.month, *lead.runners))
            headers = ("Period", *(f"{month_name[month]} index" for month in months))
            rows = [(year, *(_decimal(limited.monthly_index[year, month], 6)
                             for month in months)) for year in YEARS]
            rows.append(("Four-year median", *(_decimal(limited.monthly_profile[month].median, 6)
                                               for month in months)))
            annual_leaders_table = (
                "\n\nLimited-service monthly indices for the two leading months. "
                "Values are shown to six decimal places.\n\n" + markdown_table(headers, rows)
            )
    daily_high = profile_extrema(limited.daily_profile).high
    annual_rows = [
        (year, *(_decimal(Fraction(results[name].annual_totals[year], 1_000_000), 2)
                 for name in SERIES))
        for year in YEARS
    ]
    stress_rows = [
        (month_name[case.month], _decimal(case.median_index),
         f"${case.median_sales:,}", f"${case.minimum_sales:,} to ${case.maximum_sales:,}")
        for case in stress_cases(full.monthly_profile)
    ]

    full_monthly_omit = leave_one_year_out(full.monthly_index)
    limited_monthly_omit = leave_one_year_out(limited.monthly_index)
    full_daily_omit = leave_one_year_out(full.daily_index)
    limited_daily_omit = leave_one_year_out(limited.daily_index)
    sensitivity_rows = [
        (year, format_months(full_monthly_omit[year].low), format_months(limited_monthly_omit[year].high),
         format_months(full_daily_omit[year].low), format_months(limited_daily_omit[year].low),
         format_months(limited_daily_omit[year].high))
        for year in YEARS
    ]
    holdouts = {name: rolling_share_holdouts(results[name]) for name in SERIES}
    holdout_methods = ("Seasonal", "Prior year", "Calendar days", "Equal months")
    holdout_rows = []
    for year in YEARS[2:]:
        for name in SERIES:
            metrics = holdouts[name][year]
            errors = (metrics.seasonal_mae_pp, metrics.prior_year_mae_pp,
                      metrics.calendar_day_mae_pp, metrics.equal_month_mae_pp)
            minimum = min(errors)
            winners = ", ".join(method for method, error in zip(holdout_methods, errors)
                                if error == minimum)
            holdout_rows.append((year, LABELS[name], *(_decimal(error, 4) for error in errors), winners))

    quality = ", ".join(f"{grade}: {count}" for grade, count in sorted(provenance["quality_counts"].items()))
    symbols = provenance["publication_symbol_counts"]
    flags = ("Publication symbols are unknown for this input." if symbols is None else
             f"Publication symbols: preliminary {symbols.get('p', 0)}, revised {symbols.get('r', 0)}.")
    january_without_2022 = median(full.monthly_index[year, 1] for year in YEARS[1:])
    index_headers = ("Format", "Lowest month", "Low", "Highest month", "High", "Spread (points)")

    return f"""# Ontario restaurant sales seasonality

A four-year benchmark for budgeting and scheduling. January 2022 to December 2025.
Data retrieved {provenance["retrieved_on"]} (UTC).
[One-page summary](summary.pdf) · [Full PDF](ontario-restaurant-seasonality.pdf) · [Chart data](chart-data.md)

## 1. Overview

Use provincial history to pick months to stress-test against your store's sales, purchases and staffing needs. Monthly index 100 represents the average month within that year. Each median uses the same calendar month in four years.

{markdown_table(index_headers, monthly_rows)}

## 2. Market context

Annual nominal sales in current Canadian dollars include changes in prices, business mix and sales activity. Comparing each month with its own year makes the analysis less sensitive to differences in yearly totals.

{markdown_table(("Year", "Full-service (CAD billions)", "Limited-service (CAD billions)"), annual_rows)}

[Figure 1: all 48 monthly sales values for each format](chart-data.md#figure-1-nominal-monthly-sales).

## 3. Monthly seasonality

![Monthly median index lines and observed ranges for Ontario full-service and limited-service restaurants, with January 2022 marked for full-service.](seasonal-profile.png)

The solid and dashed lines show monthly median indices. The bands span the observed minimum and maximum in the four years. The [chart table](chart-data.md#figure-2-monthly-index-medians-and-ranges) lists each month's median and range.

For limited service, the highest median nominal monthly sales occurred in {format_months(raw_high)}. The highest monthly median index occurred in {format_months(monthly_high)}.{narrow_lead}{annual_leaders_table}

## 4. Calendar-day sensitivity

The daily index compares a month's sales per calendar day with the same year's sales per calendar day, with 100 marking the yearly average. This reduces the effect of month length. Calendar days include weekends, holidays and closures. Operators can use their own days open for staffing decisions. The highest limited-service median per-day index occurred in {format_months(daily_high)}.

{markdown_table(index_headers, daily_rows)}

[Figure 3: the monthly and per-calendar-day index comparisons](chart-data.md#figure-3-monthly-and-per-calendar-day-median-indices).

## 5. Operating example

With a CAD ${EXAMPLE_MONTHLY_BASELINE_CAD:,} full-service baseline month, multiply the baseline by the month's unrounded index divided by 100. The observed-index scenarios apply the historical minimum and maximum in the same way.

{markdown_table(("Month", "Median index (rounded)", "Median case (CAD)", "Observed-index cases (CAD)"), stress_rows)}

For a fixed annual amount, divide each monthly median by the sum of all 12 monthly medians and multiply by the annual amount. The [annual budget CSV](annual-budget.csv) allocates CAD ${annual_budget:,} for each format. It distributes leftover dollars by largest remainder and resolves tied remainders in calendar order.

Check the pattern against your own sales and days open. Use card settlement dates, fees, opening cash and dated expenses to estimate cash available. The [summary](summary.pdf) includes a dated example.

## 6. Data and methods

- The analysis uses {provenance["observations"]} published nominal sales observations, one for each Ontario format and month. Special food services and drinking places fall outside this scope.
- The monthly index is 100 times monthly sales divided by that format's average month in the same year.
- The daily index is 100 times the month's sales per calendar day divided by sales per calendar day for that format and year.
- The profile uses the median, minimum and maximum of the four yearly indices for each month. Rankings use exact ratios and retain ties. Worked scenarios select the first tied month in calendar order.
- Published quality counts: {quality}. {flags}

[Monthly sales and indices](monthly-sales.csv) · [Seasonal profiles](seasonal-profile.csv) · [All annual and omission rankings](seasonal-ranks.csv)

## 7. Interpretation and sources

The full-service January 2022 monthly index was {_decimal(full.monthly_index[2022, 1])}. Its January median was {_decimal(full.monthly_profile[1].median)} across four years and {_decimal(january_without_2022)} when 2022 was omitted. Ontario eased indoor dining restrictions at the end of January 2022. The provincial change may reflect several factors. {WITHIN_YEAR_CAVEAT}

The table recalculates the indices' monthly medians with one year omitted. It retains ties.

{markdown_table(("Year omitted", "Full-service monthly low", "Limited-service monthly high",
         "Full-service daily low", "Limited-service daily low", "Limited-service daily high"), sensitivity_rows)}

### Retrospective allocation checks for {YEARS[2]} and {YEARS[-1]}

For each held-out year, the seasonal allocation uses the median monthly indices from {YEARS[0]} through the previous year, normalized to sum to 100%. The prior-year allocation repeats the previous year's actual sales shares. The calendar-day allocation assigns each month its share of the held-out year's calendar days, including leap days. The equal-month allocation assigns one twelfth to each month.

The table gives the mean absolute error over 12 months, in percentage points, against the province's actual monthly shares of sales in each held-out year. The lowest errors are chosen before rounding, with exact ties retained.

{markdown_table(("Held-out year", "Format", *holdout_methods, "Lowest error"), holdout_rows)}

The two retrospective checks use the same published data vintage retrieved {provenance["retrieved_on"]} (UTC). Later revisions can affect historical sales. The comparison evaluates how to split a known annual total. Store-level forecasting needs separate validation.

{OBSERVED_RANGE_CAVEAT} The calculation uses the complete sales history for each study year. Prices, regional demand, business mix, opening days and revisions can make a store's sales differ from the provincial benchmark. Use local records and costs when setting an operating budget.

- [Statistics Canada table 21-10-0019-01](https://doi.org/10.25318/2110001901-eng)
- [Statistics Canada survey methodology](https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&Id=1533050)
- [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence)
- [Ontario January 2022 public health measures](https://news.ontario.ca/en/release/1001451/ontario-outlines-steps-to-cautiously-and-gradually-ease-public-health-measures)
- [Data retrieval details and source hashes](provenance.json)

{ATTRIBUTION}
"""


def publish_examples(generation, output_dir):
    """Copy the generated examples and build a deterministic, flat download."""
    files = {Path(name).name: (generation / name).read_bytes() for name in COPY_FILES}
    if files["annual-budget.csv"] != (generation / "pdf/annual-budget.csv").read_bytes():
        raise ValueError("The PDF budget companion differs from the generated budget")
    files["report.md"] = render_report_markdown(generation).encode("utf-8")
    files["chart-data.md"] = render_chart_data(generation).encode("utf-8")

    bundle = BytesIO()
    archive_files = {
        **files,
        "normalized-sales.csv": (generation / "normalized-sales.csv").read_bytes(),
    }
    with ZipFile(bundle, "w") as archive:
        for name, data in sorted(archive_files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    files["report-bundle.zip"] = bundle.getvalue()

    output_dir.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (output_dir / name).write_bytes(data)


def stage_examples(generation, output_root):
    with stage_generation(output_root, EXAMPLE_FILE_NAMES) as (bundle, published):
        publish_examples(generation, bundle)
    return published


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_root", type=Path, help="build directory containing latest.json")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--staging-root", type=Path, help="publish versioned examples under this directory")
    output.add_argument("--examples-dir", type=Path, help="write to an explicit flat directory")
    args = parser.parse_args(argv)
    generation = generation_from_latest(args.output_root)
    if args.staging_root is not None:
        staged = stage_examples(generation, args.staging_root)
    else:
        staged = args.examples_dir
        publish_examples(generation, staged)
    print(f"Staged public report examples in {staged}.")


if __name__ == "__main__":
    main()
