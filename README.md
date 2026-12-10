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

## Budget by days open

Run from the cloned repository root. Map the headers from a [monthly POS sales summary](https://squareup.com/help/ca/en/article/5381-in-app-summaries-and-reports) as shown in this synthetic example. Use `days_open` or map your actual trading days. Use `planned_days` for next year or `--planned-days FILE` with `month,planned_days` for an explicit year. Omit the plan to reuse the historical schedule. Use 0 days for closures. The CSV uses Ontario calendar-day rates for comparison and marks reopened months that use an Ontario rate for the store budget. Use `--details` for the calculation and `> store-budget.csv` to save the CSV.

```sh
uv run --locked python -m data_report.pos_budget examples/pos-trading-days.csv --month-column "Report Month" --sales-column "Net Sales" --days-open-column "Trading Days" --series full_service --annual-budget-cad 960000
```

```text
Split CAD 960,000 across 12 months for full-service restaurants using sales per open day.
source_month,net_sales_cad,store_share_pct,ontario_share_pct,share_gap_pp,store_budget_cad,ontario_budget_cad,budget_month,series,budget_gap_cad,basis,days_open,planned_days,store_sales_per_open_day_cad,store_daily_index,ontario_daily_index,budget_basis_cad_per_day,status
2025-01,68420.75,7.0986,7.4405,-0.3419,68146,71429,2026-01,full_service,-3283,sales_per_open_day,25,26,2736.83,78.31,81.50,2736.83,open
2025-02,0.00,7.4196,7.4729,-0.0532,71229,71739,2026-02,full_service,-510,sales_per_open_day,0,24,,,88.67,3099.00,historical_closed|ontario_fallback
2025-03,78115.42,0.0000,0.0000,0.0000,0,0,2026-03,full_service,0,sales_per_open_day,26,0,3004.44,85.97,93.70,3004.44,planned_closed
2025-04,80331.00,7.7055,8.3217,-0.6162,73973,79888,2026-04,full_service,-5915,sales_per_open_day,26,25,3089.65,88.41,94.80,3089.65,open
2025-05,91774.58,9.1553,9.6289,-0.4736,87891,92438,2026-05,full_service,-4547,sales_per_open_day,27,27,3399.06,97.26,101.56,3399.06,open
2025-06,99223.45,9.8984,9.8727,0.0257,95025,94778,2026-06,full_service,247,sales_per_open_day,26,26,3816.29,109.20,108.14,3816.29,open
2025-07,107842.18,10.7582,9.8005,0.9577,103279,94085,2026-07,full_service,9194,sales_per_open_day,27,27,3994.15,114.29,103.37,3994.15,open
2025-08,112406.11,11.2135,10.0234,1.1901,107649,96224,2026-08,full_service,11425,sales_per_open_day,27,27,4163.19,119.12,105.72,4163.19,open
2025-09,93025.70,9.2801,9.3097,-0.0296,89089,89373,2026-09,full_service,-284,sales_per_open_day,26,26,3577.91,102.38,101.97,3577.91,open
2025-10,88194.07,8.7981,9.2442,-0.4460,84462,88744,2026-10,full_service,-4282,sales_per_open_day,27,27,3266.45,93.47,97.50,3266.45,open
2025-11,82660.39,8.2461,8.8261,-0.5800,79162,84730,2026-11,full_service,-5568,sales_per_open_day,25,25,3306.42,94.61,100.54,3306.42,open
2025-12,104518.36,10.4266,10.0596,0.3670,100095,96572,2026-12,full_service,3523,sales_per_open_day,26,26,4019.94,115.03,110.19,4019.94,open
```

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
