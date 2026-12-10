# Use the budget tools and reports

## Start with the budget workbook

Open the [budget workbook](../examples/annual-budget.xlsx). Enter a whole-dollar target in B4, up to the limit shown in G5, and pick a restaurant format in D4.

To compare with store sales, enter the year of your POS records in B6, monthly sales in B9:B20, and days open in C9:C20. Columns E to G show how your sales shares compare with Ontario's. Column I, `Ontario budget (CAD)`, splits the target using the provincial shares. The workbook rounds those shares before allocating dollars, which can shift a dollar between months compared with the CLI budget.

## Write an Ontario budget CSV

See the [Ontario budget example](../README.md#write-an-ontario-budget-csv) for the command.
Use `--series limited_service` for limited-service eating places.
The file name includes the format. A rerun in the same folder warns when it replaces that format's file.
Use `--output-dir output/ontario` to save the budget in a different folder.
Use `--details` to see the benchmark source and retrieval date.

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

Use `--month-column` and `--sales-column` to read different POS headers with the same CSV output columns.
Use `--plan-year 2027` to add `budget_month`, `series`, `budget_gap_cad`, and `basis` to the CSV.
`source_month` still names the month in the POS file. `budget_gap_cad` is the store budget minus the Ontario budget.
Use `--details` to explain how the store and Ontario shares are calculated on standard error.

## Budget by days open

Map the headers from a [monthly POS sales summary](https://squareup.com/help/ca/en/article/5381-in-app-summaries-and-reports) as shown in this synthetic example. Use `days_open` or map your actual trading days.
An inline `planned_days` column uses the year after the POS records by default. Use `--plan-year` to set a different year.
A separate `--planned-days FILE` uses the year in its `month` column. If you also pass `--plan-year`, the years must match.
Omit the plan to reuse the historical day counts. With no plan or year option, budget months use the POS year.
Use 0 days for closures. The CSV adds day counts, rates, indices, and a status for each month. Reopened months that use an Ontario rate for the store budget show `ontario_fallback`.

```sh
python3 -m data_report.pos_budget examples/pos-trading-days.csv --month-column "Report Month" --sales-column "Net Sales" --days-open-column "Trading Days" --series full_service --annual-budget-cad 960000
```

The opening line goes to standard error. The CSV goes to standard output.
The excerpt shows January open, February reopened, and March closed in the plan.
Run the command for all 12 months.
Ontario rates use calendar days. Run with `--details` for the calculation.

```text
Split CAD 960,000 across 12 months for full-service restaurants using sales per open day.
source_month,net_sales_cad,store_share_pct,ontario_share_pct,share_gap_pp,store_budget_cad,ontario_budget_cad,budget_month,series,budget_gap_cad,basis,days_open,planned_days,store_sales_per_open_day_cad,store_daily_index,ontario_daily_index,budget_basis_cad_per_day,status
2025-01,68420.75,7.0986,7.4405,-0.3419,68146,71429,2026-01,full_service,-3283,sales_per_open_day,25,26,2736.83,78.31,81.50,2736.83,open
2025-02,0.00,7.4196,7.4729,-0.0532,71229,71739,2026-02,full_service,-510,sales_per_open_day,0,24,,,88.67,3099.00,historical_closed|ontario_fallback
2025-03,78115.42,0.0000,0.0000,0.0000,0,0,2026-03,full_service,0,sales_per_open_day,26,0,3004.44,85.97,93.70,3004.44,planned_closed
```

### Make a separate opening schedule

Run this block from the repository root. It creates a fresh temporary directory.
It writes the synthetic 2025 sales and trading days to `sales-days.csv` and the 2026 schedule to `plan.csv`.

```sh
sample_dir=$(python3 - <<'PYTHON'
import csv
from pathlib import Path
from tempfile import mkdtemp

with open("examples/pos-trading-days.csv", newline="", encoding="utf-8") as source:
    rows = list(csv.DictReader(source))

sample_dir = Path(mkdtemp(prefix="pos-budget-"))
with (sample_dir / "sales-days.csv").open("x", newline="", encoding="utf-8") as history:
    writer = csv.writer(history)
    writer.writerow(("month", "net_sales_cad", "days_open"))
    for row in rows:
        writer.writerow((row["Report Month"], row["Net Sales"], row["Trading Days"]))

with (sample_dir / "plan.csv").open("x", newline="", encoding="utf-8") as plan:
    writer = csv.writer(plan)
    writer.writerow(("month", "planned_days"))
    for row in rows:
        writer.writerow(("2026-" + row["Report Month"][5:], row["planned_days"]))

print(sample_dir, end="")
PYTHON
) &&
python3 -m data_report.pos_budget "$sample_dir/sales-days.csv" --series full_service --annual-budget-cad 960000 --planned-days "$sample_dir/plan.csv"
```

The command produces the same CSV and terminal message as the example above.

## Read or rebuild the report

![Ontario's monthly sales indices are lowest in February for both restaurant formats. Full service peaks in December and limited service peaks in August.](../examples/seasonal-profile.png)

An index of 100 is the average month of the same year. The shaded range spans 2022–2025. See the [full report](../examples/ontario-restaurant-seasonality.pdf), [one-page summary](../examples/summary.pdf), or [chart data](../examples/chart-data.md). The local report bundle also includes `chart-data.html` for the PDF's figure links. Install [uv](https://docs.astral.sh/uv/) to rebuild the report.

```sh
uv run --locked python -m data_report --report --snapshot
```

The build prints these lines to standard output.

```text
Built the Ontario sales report for 2022 to 2025.
Open output/latest.json to find the report files.
```

Use `--report` to build the reports and supporting tables. With `--snapshot`, the report uses the bundled data. Omitting `--snapshot` downloads the current Statistics Canada table to pick up revisions to the same 2022–2025 observations. Both budget commands always use the bundled years.

Use `--save-source-zip` on a live report run to keep the downloaded archive.

The main command exits with status 2 for invalid options, including when both `--series` and `--report` are omitted. It exits with status 1 if loading data or writing output fails.
