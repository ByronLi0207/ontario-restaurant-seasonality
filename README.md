# Ontario Restaurant Sales Seasonality: A monthly budget benchmark

<img src="docs/portfolio/cover.png" alt="Ontario restaurant sales lines from January to December, with the full-service February low labeled 82.8" width="540">

<sub>Median monthly sales indices for Ontario restaurants from 2022 to 2025. An index of 100 represents the same year's average month.</sub>

Restaurant owners and finance teams can use this benchmark to choose which months to stress-test and set monthly sales targets. February had the lowest median full-service monthly sales index, **82.8** on a scale where the same year's average month is **100**. In the illustrative **CAD $960,000** full-service annual budget, February receives **CAD $65,995**. See the [seasonal profile CSV](examples/seasonal-profile.csv) and the [annual budget CSV](examples/annual-budget.csv).

## Installation and use

Install Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.9–3.13 before rebuilding the examples from the bundled snapshot.

```sh
git clone https://github.com/ByronLi0207/ontario-restaurant-seasonality.git
cd ontario-restaurant-seasonality
uv run --locked python -m data_report --snapshot
```

Open the generated `pdf/summary.pdf` in the printed output directory or read the [published one-page brief](examples/summary.pdf).

From the repository root, regenerate the cover with `uv run --locked python docs/portfolio/make_cover.py`.

See the [benchmark method](#benchmark-overview), [validation checks](CONTRIBUTING.md), [data limitations](#data-and-limitations), and [citation details](CITATION.cff).

## Benchmark overview

Choose which months to stress-test in an Ontario restaurant budget using the median of each calendar month's within-year sales indices.

Use the [editable budget worksheet](examples/annual-budget.xlsx) to compare monthly store sales with the provincial shares. The [one-page brief](examples/summary.pdf) follows a full-service February sales case into a dated cash schedule. Read the [full report in your browser](examples/report.md) or download the [report bundle](examples/report-bundle.zip) to keep both PDFs and their linked files together. Open the [chart descriptions and tables](examples/chart-data.md) directly on GitHub. The analysis uses unadjusted nominal sales from Statistics Canada for 2022 through 2025.

<!-- BEGIN RELEASE PREVIEW -->

![Median within-year monthly sales indices with observed ranges for two Ontario restaurant formats. The full-service median peaks in December. The limited-service median peaks in August, ahead of July by 0.24 index points.](examples/seasonal-profile.png)

<!-- END RELEASE PREVIEW -->

Each band shows the observed minimum and maximum across four years. Per-calendar-day indices count every calendar day, including days when stores may be closed. Use the provincial pattern to choose which months to test against your own sales and operating calendar.

<!-- BEGIN RELEASE FINDINGS -->

In the release snapshot retrieved on December 1, 2026, each monthly or per-calendar-day median uses one index per study year. An index of 100 represents the same year's average month or day.

| Restaurant format | Monthly low | Monthly high | Per-calendar-day low | Per-calendar-day high |
| --- | --- | --- | --- | --- |
| Full-service restaurants | February (82.8) | December (113.9) | January (82.6) | December (111.7) |
| Limited-service eating places | February (83.7) | August (108.3) | January (86.3) | June (107.0) |

For limited service, the highest median nominal monthly sales occurred in July. On the monthly index, August led July by 0.24 points.

The omission columns recalculate the monthly medians without the named year.

| Year | Limited-service monthly leader in that year | Limited-service monthly leader without that year | Full-service monthly low without that year |
| --- | --- | --- | --- |
| 2022 | July | August | February |
| 2023 | July | August | February |
| 2024 | August | August | February |
| 2025 | August | July | January |

Both per-calendar-day lows and the limited-service daily high hold when any one year is omitted.

<!-- END RELEASE FINDINGS -->

- [Monthly nominal sales and both indices (CSV)](examples/monthly-sales.csv)
- [Chart data with monthly and daily medians and ranges (CSV)](examples/seasonal-profile.csv)
- [Full report (PDF)](examples/ontario-restaurant-seasonality.pdf)
- [Annual and leave-one-year-out rankings for both formats (CSV)](examples/seasonal-ranks.csv)
- [Source metadata and hashes (JSON)](examples/provenance.json)
- [Portfolio description](examples/portfolio.md)

## Installation and quick start

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) and use Python 3.9 through 3.13. Rebuild the PDF, chart, CSV, and provenance outputs from the bundled snapshot with one command from the repository root:

```sh
uv run --locked python -m data_report --snapshot
```

Open the printed `output/runs/<id>/pdf/summary.pdf` path first. The run prints its generation directory, and `output/latest.json` also points to that directory. The first run installs the locked dependencies. Keep the HTML chart companion and budget CSV beside the PDFs when moving the generated files. To stage the browser report and ZIP, follow the [contributor refresh steps](CONTRIBUTING.md#refresh-the-release-data).

## Allocate a fixed annual sales budget

Open the [editable worksheet](examples/annual-budget.xlsx). Set the whole-dollar annual budget in B4 within the limit shown in G5, select a restaurant format in D4, and enter the POS record year in B6. Replace the synthetic monthly sales and days open in B9:C20. Review the budget and format messages in J4:J5 and the monthly input checks in J9:J20. The worksheet uses the selected year's month lengths, including leap-year February.

With the synthetic inputs and full-service format selected, February accounts for 6.4% of annual store sales (CAD $62,100 of CAD $969,000). Ontario's benchmark assigns February 6.9%, for a store difference of -0.5 percentage points. Use that gap to choose February for a cash stress test with the store's own cost and card settlement dates.

![Synthetic full-service worksheet with editable sample inputs, February's 6.4% store share and 6.9% Ontario share highlighted, and a CAD 960,000 allocation with zero unallocated.](examples/annual-budget-preview.png)

The worksheet normalizes rounded published shares. The CLI allocates from exact fractions. Rounding can move a dollar between months, as in the CAD $893,540 full-service and CAD $2,399,251 limited-service cases. The 12 allocations in each calculation still sum to the selected annual budget.

The [annual budget CSV](examples/annual-budget.csv) is a static export that allocates CAD $960,000 across 12 months for each restaurant format. It displays rounded shares. The command uses exact shares, assigns leftover whole dollars by largest fractional remainder, and breaks exact ties by calendar order. The 12 dollar amounts sum to the chosen annual total for each format.

<!-- BEGIN RELEASE WORKED BUDGET -->

For a standalone full-service February stress case, multiply the CAD $80,000 monthly baseline by the unrounded February index divided by 100. The index is about 82.764750709. The result is CAD $66,211.80 to the nearest cent and CAD $66,212 to the nearest dollar. In the default CAD $960,000 fixed annual plan, February receives CAD $65,995 because its share uses the sum of all 12 median indices as the denominator.

<!-- END RELEASE WORKED BUDGET -->

To regenerate the CSV allocations, set a whole-dollar annual amount in the command below. Both PDFs use the illustrative CAD $80,000 monthly baseline.

```sh
uv run --locked python -m data_report --snapshot --annual-budget-cad 780000
```

## Refresh from Statistics Canada

Run the same command without `--snapshot` to download the current public table and rebuild the report for the same 2022 through 2025 window:

```sh
uv run --locked python -m data_report
```

The live download requires internet access. Both modes run without a Statistics Canada account, API key, or GPU.

To retain the exact ZIP consumed by the same live build, add `--save-source-zip`:

```sh
uv run --locked python -m data_report --save-source-zip
```

The generation contains `source-archive.zip`, whose SHA-256 is recorded in `provenance.json`.

## Generated files

Each successful build writes a complete generation under `output/runs/<id>/` and prints its location. Open `output/latest.json` and resolve the `generation` path relative to `output/` to find the latest complete set. The pointer updates after all files are ready. Earlier generations remain available for comparison.

| File within a generation | Contents |
| --- | --- |
| `pdf/ontario-restaurant-seasonality.pdf` | Full report with section bookmarks |
| `pdf/summary.pdf` | One-page brief for a general audience |
| `pdf/chart-data.html` | Linked text and tables for the three PDF charts |
| `pdf/annual-budget.csv` | Copy of the annual budget for the full report's link |
| `seasonal-profile.png` | Monthly comparison chart |
| `normalized-sales.csv` | Exact normalized input used for the build |
| `monthly-sales.csv` | Nominal sales estimates, both indices, quality grade, and publication symbol |
| `seasonal-profile.csv` | Seasonal medians, observed ranges, and normalized annual budget shares |
| `seasonal-ranks.csv` | Lowest and highest months for each year and each omitted-year comparison |
| `annual-budget.csv` | Monthly shares and whole-dollar allocations for each format |
| `provenance.json` | Input source, retrieval date, separate quality and publication symbol counts, and SHA-256 hashes |
| `source-archive.zip` | Exact upstream bytes, included with `--save-source-zip` on a live build |

Use `--output-dir PATH` to send the generated files to another directory.

In the CSVs, `receipts_cad_thousands` is the nominal sales measure named `Receipts` in the source table. Publication symbols are `p` for preliminary and `r` for revised. A blank means the source row carried neither symbol. A monthly export from a legacy snapshot uses `unknown` for an unrecorded symbol. In the ranks CSV, `year` identifies the year used in a `single_year` result or the year excluded in an `omit_year` result. Multiple tied months are separated by `|`.

## Data and limitations

The analysis uses the unadjusted Ontario series for full-service restaurants and limited-service eating places in [Statistics Canada Table 21-10-0019-01](https://doi.org/10.25318/2110001901-eng). These are provincial nominal sales totals in current Canadian dollars. They combine effects such as price changes, trading days, and changes in the mix or number of outlets. The four-year ranges describe observed outcomes. Calibrating future forecast coverage requires a separate forecast and validation. Within-year scaling preserves the timing of shocks such as the January 2022 drop. Use local sales, collections, and cost records to set operating targets.

The report includes the method and interpretation notes. Statistics Canada may revise published values over time. Use snapshot mode to reproduce the release data vintage and the [archived source ZIP](data/archive/21100019-eng-2026-12-01.zip) to audit its extraction. The code is MIT-licensed. Source data are governed by the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence). See the [data notes](data/README.md) for provenance and redistribution terms.

Adapted from Statistics Canada, Monthly survey of food services and drinking places, Table 21-10-0019-01, January 2022 to December 2025. This does not constitute an endorsement by Statistics Canada of this product.

## Tests and citation

Run the test suite with `uv run --locked pytest -q`. See [CONTRIBUTING.md](CONTRIBUTING.md) for the CI matrix and snapshot refresh steps.

Cite the project using [CITATION.cff](CITATION.cff). Cite Statistics Canada separately when using its data.

## Development note

This project was developed with AI coding assistants under the author's direction; the author reviewed the code, tests and documentation.
