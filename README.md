# ontario-restaurant-seasonality

Ontario restaurant owners and analysts can use this project to split a yearly sales target
into monthly budgets and see how their store's sales pattern compares with the province's.
It covers full-service restaurants and limited-service eating places.

![Ontario's monthly sales indices are lowest in February for both restaurant formats. Full service peaks in December and limited service peaks in August.](examples/seasonal-profile.png)

## Run from a checkout

Run the budget commands from the repository checkout with Python 3.9 to 3.13.

Install [uv](https://docs.astral.sh/uv/) to rebuild the report.

## Write an Ontario budget CSV

```sh
python3 -m data_report --series full_service --annual-budget-cad 960000
```

```text
Split CAD 960,000 across 12 months for full-service restaurants.
Open output/annual-budget.csv.
```

The 12 monthly allocations add up to the target in whole Canadian dollars.
In the CSV, `annual_budget_share` is the fraction of the target assigned to each month.
`allocated_cad` is that month's budget after rounding.

## More commands

| Task | Command | Guide |
| --- | --- | --- |
| Budget for limited-service eating places | `python3 -m data_report --series limited_service --annual-budget-cad 960000` | [Ontario budget CSV](docs/usage.md#write-an-ontario-budget-csv) |
| Save the Ontario budget in a different folder | `python3 -m data_report --series full_service --annual-budget-cad 960000 --output-dir output/ontario` | [Ontario budget CSV](docs/usage.md#write-an-ontario-budget-csv) |
| Show the Ontario budget's data source and date | `python3 -m data_report --series full_service --annual-budget-cad 960000 --details` | [Ontario budget CSV](docs/usage.md#write-an-ontario-budget-csv) |
| Compare a store budget with Ontario | `python3 -m data_report.pos_budget examples/pos-monthly-sales.csv --series full_service --annual-budget-cad 960000` | [Store budget from POS sales](docs/usage.md#write-a-store-budget-from-pos-sales) |
| Save the store budget as CSV | `python3 -m data_report.pos_budget examples/pos-monthly-sales.csv --series full_service --annual-budget-cad 960000 > store-budget.csv` | [Store budget from POS sales](docs/usage.md#write-a-store-budget-from-pos-sales) |
| Map POS headers and budget by days open | `uv run --locked python -m data_report.pos_budget examples/pos-trading-days.csv --month-column "Report Month" --sales-column "Net Sales" --days-open-column "Trading Days" --series full_service --annual-budget-cad 960000` | [Budget by days open](docs/usage.md#budget-by-days-open) |
| Show how the store budget was calculated | `python3 -m data_report.pos_budget examples/pos-monthly-sales.csv --series full_service --annual-budget-cad 960000 --details` | [Store budget from POS sales](docs/usage.md#write-a-store-budget-from-pos-sales) |
| Supply next year's opening days in a separate CSV | `python3 -m data_report.pos_budget sales-days.csv --series full_service --annual-budget-cad 960000 --planned-days plan.csv` | [Make a separate opening schedule](docs/usage.md#make-a-separate-opening-schedule) |
| Build the report from bundled data | `uv run --locked python -m data_report --report --snapshot` | [Read or rebuild the report](docs/usage.md#read-or-rebuild-the-report) |
| Build the report from the latest data release | `uv run --locked python -m data_report --report` | [Read or rebuild the report](docs/usage.md#read-or-rebuild-the-report) |
| Keep a copy of the latest data release | `uv run --locked python -m data_report --report --save-source-zip` | [Read or rebuild the report](docs/usage.md#read-or-rebuild-the-report) |

The [budget workbook](examples/annual-budget.xlsx) runs in a spreadsheet.
See [where to enter your target and sales](docs/usage.md#start-with-the-budget-workbook).

Read the [one-page summary](examples/summary.pdf), the [full report](examples/ontario-restaurant-seasonality.pdf),
or the [chart data](examples/chart-data.html).

Make the two sample CSVs before running the separate-schedule command.
The latest-data commands download the current Statistics Canada table.

## Input format

- Enter the annual target in whole Canadian dollars.
- Use a comma-delimited UTF-8 POS file with one row for each month of a calendar year.
- Use `month` in `YYYY-MM` format and `net_sales_cad` for sales before tax.
- Keep at most two decimal places in sales amounts and quote amounts that contain commas.
- For a schedule-based budget, supply `days_open` and optionally `planned_days`.

## Data and limits

- Both budget commands use the bundled 2022–2025 Ontario sales.
- A store's annual sales must be positive. Recover missing sales and use zero for actual zero sales.
- A schedule can use zero days for a closure. A month that reopens can use an Ontario rate.
- The workbook rounds Ontario shares first, which can shift a dollar between months.

## Tests

```sh
uv run --locked pytest -q
```

## Licence and data sources

The source is the unadjusted Ontario series in [Statistics Canada Table 21-10-0019-01](https://doi.org/10.25318/2110001901-eng). These province-wide sales totals are in current dollars. Prices, the number of trading days, and the number of outlets can all affect the totals. Use local records when setting a store's operating budget.

Adapted from Statistics Canada, Monthly survey of food services and drinking places, Table 21-10-0019-01, January 2022 to December 2025. This does not constitute an endorsement by Statistics Canada of this product. The data are under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence); see [data/README.md](data/README.md).

See [maintaining the data and reports](docs/maintaining.md). The code uses the MIT licence.

Developed with AI coding assistants under the author's direction.
