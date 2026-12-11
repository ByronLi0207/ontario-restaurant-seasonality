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

For a spreadsheet, [use the budget workbook](docs/usage.md#start-with-the-budget-workbook).

```sh
python3 -m data_report --series full_service --annual-budget-cad 960000
```

```text
Split CAD 960,000 across 12 months for full-service restaurants.
Open output/annual-budget-full_service.csv.
```

See the [budget options](docs/usage.md#write-an-ontario-budget-csv) for CSV columns, formats, and output folders.

By default, the tool takes each month's median share of Ontario's annual sales across the bundled years and scales the
shares to add up to 100%. This gives you a multi-year benchmark for your monthly budget. The median is the middle value
after sorting the shares, or the average of the middle pair.

For a budget that follows the latest provincial sales pattern, add `--prior-year` to
[use only the latest year in the bundled data](docs/usage.md#use-the-latest-years-sales-shares).
The prior-year method had the lowest average absolute error in monthly sales shares in all four
[checks of past Ontario sales](examples/report.md#retrospective-allocation-checks-for-2024-and-2025).
For full-service restaurants in 2024, the median had slightly higher error than an equal split across months.
The checks cover province-wide sales in 2024 and 2025.

## More commands

Run these commands from the repository root after cloning.

| Task | Command |
| --- | --- |
| [Budget with real beverage receipts](docs/case-austin-receipts.md#use-the-bundled-receipts) | `python3 -m data_report.pos_budget examples/austin-2025-cad.csv --series full_service --annual-budget-cad 3549006 > austin-budget.csv` |
| [Rebuild the Ontario report](docs/usage.md#read-or-rebuild-the-report) | `uv run --locked python -m data_report --report --snapshot` |

See how to [budget several stores](docs/usage.md#budget-several-stores), [compare two budgets for approval](docs/usage.md#compare-two-budgets-for-approval), [revise a budget after month close](docs/usage.md#revise-a-budget-after-month-close), [import the monthly and annual CSVs](docs/usage.md#import-the-monthly-and-annual-csvs), and [build a month-close handoff](docs/usage.md#build-a-month-close-handoff).

The [usage guide](docs/usage.md) has full commands and example output.

Read the [one-page summary](examples/summary.pdf), the [full report](examples/ontario-restaurant-seasonality.pdf),
or the [chart data](examples/chart-data.md).

## Data and limits

Both budget commands use the bundled 2022–2025 Ontario sales. The totals cover the whole
province and reflect the prices in each year. Trading days and the number of locations can also
affect the totals. Use your own records to set a store's operating budget.

## Tests

```sh
uv run --locked pytest -q
```

## Licence and data sources

The source is the unadjusted Ontario series in [Statistics Canada Table 21-10-0019-01](https://doi.org/10.25318/2110001901-eng).

Adapted from Statistics Canada, Monthly survey of food services and drinking places, Table 21-10-0019-01, January 2022 to December 2025. This does not constitute an endorsement by Statistics Canada of this product. The data are under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence); see [data/README.md](data/README.md).

See [maintaining the data and reports](docs/maintaining.md). The code uses the MIT licence.

Developed with AI coding assistants under the author's direction.
