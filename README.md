# ontario-restaurant-seasonality

Split a yearly restaurant sales target into monthly budgets and compare your store's sales pattern with Ontario's.

![Ontario's monthly sales indices are lowest in February for both restaurant formats. Full service peaks in December and limited service peaks in August.](examples/seasonal-profile.png)

## Run from a checkout

Clone the repository with Git, then run the budget commands with Python 3.9 to 3.13.

```sh
git clone https://github.com/ByronLi0207/ontario-restaurant-seasonality.git
cd ontario-restaurant-seasonality
```

Install [uv](https://docs.astral.sh/uv/) to rebuild the report.

## Write an Ontario budget CSV

To work in a spreadsheet, open the [budget workbook](examples/annual-budget.xlsx)
and [enter your target and sales](docs/usage.md#start-with-the-budget-workbook).

```sh
python3 -m data_report --series full_service --annual-budget-cad 960000
```

```text
Split CAD 960,000 across 12 months for full-service restaurants.
Open output/annual-budget-full_service.csv.
```

The 12 monthly allocations add up to the target in whole Canadian dollars.
In the CSV, `annual_budget_share` is the fraction of the target assigned to each month.
`allocated_cad` is that month's budget after rounding.

Use `--series limited_service` for limited-service eating places. Each format has its own file.
See the [budget options](docs/usage.md#write-an-ontario-budget-csv) to save another run in a separate folder.

Prior-year sales shares had lower mean monthly error than the seasonal median in all four
[provincial backtests](examples/report.md#retrospective-allocation-checks-for-2024-and-2025).

## More commands

| Task | Command | Guide |
| --- | --- | --- |
| Compare a store budget with Ontario | `python3 -m data_report.pos_budget examples/pos-monthly-sales.csv --series full_service --annual-budget-cad 960000` | [Store budget from POS sales](docs/usage.md#write-a-store-budget-from-pos-sales) |
| Map POS headers and budget by days open | `python3 -m data_report.pos_budget examples/pos-trading-days.csv --month-column "Report Month" --sales-column "Net Sales" --days-open-column "Trading Days" --series full_service --annual-budget-cad 960000` | [Budget by days open](docs/usage.md#budget-by-days-open) |
| Budget several stores from daily POS sales | `python3 -m data_report.pos_budget examples/multi-location-pos.csv --location-plan examples/multi-location-plan.csv` | [Budget several stores](docs/usage.md#budget-several-stores) |
| Compare two budgets for approval | `python3 -m data_report.pos_budget examples/location-budget-original.csv --compare-with examples/location-budget-adjusted.csv --budget-month 2027-02` | [Compare two budgets](docs/usage.md#compare-two-budgets-for-approval) |
| Try a real restaurant's beverage receipts | `python3 -m data_report.pos_budget examples/austin-2025-cad.csv --series full_service --annual-budget-cad 3549006` | [Austin receipts case](docs/case-austin-receipts.md) |
| Build the report from bundled data | `uv run --locked python -m data_report --report --snapshot` | [Read or rebuild the report](docs/usage.md#read-or-rebuild-the-report) |

For a separate opening schedule, [run the example with both bundled CSVs](docs/usage.md#make-a-separate-opening-schedule).

Read the [one-page summary](examples/summary.pdf), the [full report](examples/ontario-restaurant-seasonality.pdf),
or the [chart data](examples/chart-data.md).

## Input format

- Enter the annual target in whole Canadian dollars.
- For one store, use `month` in `YYYY-MM` format and `net_sales_cad` for sales before tax.
- Keep at most two decimal places in sales amounts and quote amounts that contain commas.
- For one store with an opening schedule, supply `days_open` and optionally `planned_days`.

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
