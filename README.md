# ontario-restaurant-seasonality

How restaurant sales in Ontario move through the year, from four years of Statistics Canada's monthly survey, and a small tool that splits an annual sales budget across the months in the same pattern. It covers full-service restaurants and limited-service eating places, 2022 to 2025.

<!-- BEGIN RELEASE PREVIEW -->

![Median within-year monthly sales indices with observed ranges for two Ontario restaurant formats. The full-service median peaks in December. The limited-service median peaks in August, ahead of July by 0.24 index points.](examples/seasonal-profile.png)

<!-- END RELEASE PREVIEW -->

An index of 100 is the average month of the same year. The shaded range is the lowest and highest value over the four years.

## Split your own annual budget

Needs [uv](https://docs.astral.sh/uv/) and Python 3.9 to 3.13.

```sh
git clone https://github.com/ByronLi0207/ontario-restaurant-seasonality.git
cd ontario-restaurant-seasonality
uv run python -m data_report --snapshot --annual-budget-cad 960000
```

The command prints the folder it wrote to. `annual-budget.csv` in that folder has one row per month and format:

```csv
month,series,monthly_median_index,annual_budget_share,annual_budget_cad,allocated_cad
01,full_service,84.102192,0.0698557131,960000,67061
02,full_service,82.764751,0.0687448277,960000,65995
03,full_service,96.810435,0.0804112450,960000,77195
```

The same split is in a spreadsheet, [examples/annual-budget.xlsx](examples/annual-budget.xlsx), where the annual figure can be typed into a cell.

<!-- BEGIN RELEASE WORKED BUDGET -->

For a standalone full-service February stress case, multiply the CAD $80,000 monthly baseline by the unrounded February index divided by 100. The index is about 82.764750709. The result is CAD $66,211.80 to the nearest cent and CAD $66,212 to the nearest dollar. In the default CAD $960,000 fixed annual plan, February receives CAD $65,995 because its share uses the sum of all 12 median indices as the denominator.

<!-- END RELEASE WORKED BUDGET -->

## What the data show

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

The full write-up is a seven-page report, [examples/ontario-restaurant-seasonality.pdf](examples/ontario-restaurant-seasonality.pdf), with a [one-page summary](examples/summary.pdf).

## Other outputs

| File | Contents |
| --- | --- |
| `seasonal-profile.csv` | median index and range for each month and format |
| `seasonal-ranks.csv` | lowest and highest months, with each year left out in turn |
| `monthly-sales.csv` | the sales figures used |
| `pdf/` | the report, the summary and the chart data |

Without `--snapshot` the command downloads the current table from Statistics Canada instead of using the copy in `data/`.

## Data and limits

- The source is the unadjusted Ontario series in [Statistics Canada Table 21-10-0019-01](https://doi.org/10.25318/2110001901-eng). These are province-wide totals in current dollars, so they include price changes, the number of trading days and changes in the number of outlets.
- Each median is taken over four values. The pattern describes these four years. It is not a forecast.
- One restaurant can differ a great deal from the provincial total. Use your own sales history where you have it.

Adapted from Statistics Canada, Monthly survey of food services and drinking places, Table 21-10-0019-01, January 2022 to December 2025. This does not constitute an endorsement by Statistics Canada of this product. The data are under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence); see [data/README.md](data/README.md).

## Tests

```sh
uv run --locked pytest -q
```

Steps for refreshing the data snapshot are in [docs/maintaining.md](docs/maintaining.md). The code is under the MIT license.

Developed with AI coding assistants under the author's direction.
