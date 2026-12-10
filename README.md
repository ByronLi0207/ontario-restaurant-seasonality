# ontario-restaurant-seasonality

Ontario restaurant owners and analysts can use this project to split a yearly sales target into monthly budgets and see how their store's sales pattern compares with the province's. It covers full-service restaurants and limited-service eating places.

## Start with the budget workbook

Open the [budget workbook](examples/annual-budget.xlsx). Enter a whole-dollar target in B4, up to the limit shown in G5, and pick a restaurant format in D4.

To compare with store sales, enter the year of your POS records in B6, monthly sales in B9:B20, and days open in C9:C20. Columns E to G show how your sales shares compare with Ontario's. Column I, `Ontario budget (CAD)`, always splits the target using the provincial shares. The workbook rounds those shares before allocating dollars, which can shift a dollar between months compared with the command below.

The benchmark uses 2022–2025. Repeating the prior year's sales shares had lower error than the seasonal median in all four [provincial backtests](examples/report.md#retrospective-allocation-checks-for-2024-and-2025). For full service in 2024, the mean monthly errors were 0.21 and 0.49 percentage points, respectively.

## Write an Ontario budget CSV

Run the budget commands from the repository checkout with Python 3.9 to 3.13.

```sh
python3 -m data_report --series full_service --annual-budget-cad 960000
```

```text
Split CAD 960,000 across 12 months for full-service restaurants.
Open output/annual-budget.csv.
```

The 12 monthly allocations add up to the target in whole Canadian dollars. Use `--series limited_service` for limited-service eating places. `--output-dir` sets the folder. `--details` shows the benchmark source and retrieval date.

## Write a store budget from POS sales

Save a comma-delimited UTF-8 CSV with headers `month` (`YYYY-MM`) and `net_sales_cad` (before tax, at most two decimal places). Total transactions by month and supply one row for each of the 12 months of a calendar year. Quote amounts that contain commas. The year's sales must be positive.

Enter zero only when sales really were zero. Recover missing sales before running the command. For example, if February 2025 had no sales, the command prints this warning separately from the CSV.

```text
The store budget assigns CAD 0 to 2025-02 because sales were zero. If the store will be open in those months, review the Ontario budget column.
```

```sh
python3 -m data_report.pos_budget examples/pos-monthly-sales.csv --series full_service --annual-budget-cad 960000
```

The command prints CSV to the terminal. Add `> store-budget.csv` to save it. Here are the header and first two months.

```csv
source_month,net_sales_cad,store_share_pct,ontario_share_pct,share_gap_pp,store_budget_cad,ontario_budget_cad
2025-01,68420.75,6.3859,6.9856,-0.5996,61305,67061
2025-02,64918.20,6.0590,6.8745,-0.8155,58167,65995
```

The share gap is store minus Ontario, in percentage points. Each of the two budget columns adds up to the annual target.

## Read or rebuild the report

![Ontario's monthly sales indices are lowest in February for both restaurant formats. Full service peaks in December and limited service peaks in August.](examples/seasonal-profile.png)

An index of 100 is the average month of the same year. The shaded range spans 2022–2025. See the [full report](examples/ontario-restaurant-seasonality.pdf), [one-page summary](examples/summary.pdf), or [chart data](examples/chart-data.html). Install [uv](https://docs.astral.sh/uv/) to rebuild the report.

```sh
uv run --locked python -m data_report --report --snapshot
```

```text
Built the Ontario sales report for 2022 to 2025.
Open output/latest.json to find the report files.
```

Use `--report` to build the reports and supporting tables. With `--snapshot`, the report uses the bundled data. Omitting `--snapshot` downloads the current Statistics Canada table to pick up revisions to the same 2022–2025 observations. Both budget commands always use the bundled years.

The main command exits with status 2 for invalid options, including when both `--series` and `--report` are omitted. It exits with status 1 if loading data or writing output fails.

## Data and limits

The source is the unadjusted Ontario series in [Statistics Canada Table 21-10-0019-01](https://doi.org/10.25318/2110001901-eng). These province-wide sales totals are in current dollars. Prices, the number of trading days, and the number of outlets can all affect the totals. Use local records when setting a store's operating budget.

Adapted from Statistics Canada, Monthly survey of food services and drinking places, Table 21-10-0019-01, January 2022 to December 2025. This does not constitute an endorsement by Statistics Canada of this product. The data are under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence); see [data/README.md](data/README.md).

## Tests

```sh
uv run --locked pytest -q
```

See [maintaining the data and reports](docs/maintaining.md). The code uses the MIT licence.

Developed with AI coding assistants under the author's direction.
