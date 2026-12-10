# ontario-restaurant-seasonality

How restaurant sales in Ontario move through the year, from four years of Statistics Canada's monthly survey, and a small tool that splits an annual sales budget across the months in the same pattern. It covers full-service restaurants and limited-service eating places, 2022 to 2025.

<!-- BEGIN RELEASE PREVIEW -->

![Median within-year monthly sales indices with observed ranges for two Ontario restaurant formats. The full-service median peaks in December. The limited-service median peaks in August, ahead of July by 0.24 index points.](examples/seasonal-profile.png)

<!-- END RELEASE PREVIEW -->

An index of 100 is the average month of the same year. The shaded range is the lowest and highest value over the four years.

## Split your own annual budget

Needs Git, [uv](https://docs.astral.sh/uv/), and Python 3.9 to 3.13.

```sh
git clone https://github.com/ByronLi0207/ontario-restaurant-seasonality.git
cd ontario-restaurant-seasonality
uv run --locked python -m data_report --snapshot --annual-budget-cad 960000
```

Open the printed `output/runs/<id>/annual-budget.csv` path. The file has one row per month and format. The first three rows are shown below.

```csv
month,series,monthly_median_index,annual_budget_share,annual_budget_cad,allocated_cad
01,full_service,84.102192,0.0698557131,960000,67061
02,full_service,82.764751,0.0687448277,960000,65995
03,full_service,96.810435,0.0804112450,960000,77195
```

In the [budget spreadsheet](examples/annual-budget.xlsx), enter a whole-dollar target in B4 (up to the limit in G5) and select the format in D4. The worksheet uses rounded shares, so it can move a dollar between months compared with the command. Both totals equal the target.

<!-- BEGIN RELEASE WORKED BUDGET -->

For a standalone full-service February stress case, multiply the CAD $80,000 monthly baseline by the unrounded February index divided by 100. The index is about 82.764750709. The result is CAD $66,211.80 to the nearest cent and CAD $66,212 to the nearest dollar. In the default CAD $960,000 fixed annual plan, February receives CAD $65,995 because its share uses the sum of all 12 median indices as the denominator.

<!-- END RELEASE WORKED BUDGET -->

## Split a budget from POS sales

From the repository root, give the command a comma-delimited UTF-8 CSV. Total POS transactions by month before running the command. Use the headers `month` (`YYYY-MM`) and `net_sales_cad` (before tax, up to two decimal places).
Provide all 12 months from one calendar year, one row per month. Enter zero for a closed month, fill in missing sales, and quote amounts with thousands separators (for example, `"12,500.25"`). Annual sales must be positive.
Blank rows are ignored. Extra columns can stay if each row matches the header.
The command compares store shares with the bundled 2022-2025 Ontario benchmark for `full_service` or `limited_service`. The gap is store minus Ontario in percentage points. Both allocations sum to the target in whole CAD dollars.

```sh
uv run --locked python -m data_report.pos_budget examples/pos-monthly-sales.csv --series full_service --annual-budget-cad 960000
```

```csv
source_month,net_sales_cad,store_share_pct,ontario_share_pct,share_gap_pp,store_budget_cad,ontario_budget_cad
2025-01,68420.75,6.3859,6.9856,-0.5996,61305,67061
2025-02,64918.20,6.0590,6.8745,-0.8155,58167,65995
2025-03,78115.42,7.2908,8.0411,-0.7504,69991,77195
2025-04,80331.00,7.4975,7.8633,-0.3658,71976,75488
2025-05,91774.58,8.5656,8.7056,-0.1400,82230,83574
2025-06,99223.45,9.2608,8.9701,0.2908,88904,86113
2025-07,107842.18,10.0653,8.8726,1.1926,96626,85177
2025-08,112406.11,10.4912,9.0621,1.4291,100716,86996
2025-09,93025.70,8.6824,8.4701,0.2123,83351,81313
2025-10,88194.07,8.2314,8.3576,-0.1262,79022,80233
2025-11,82660.39,7.7150,8.3399,-0.6249,74064,80063
2025-12,104518.36,9.7550,9.4575,0.2975,93648,90792
```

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
