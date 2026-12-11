# Use the budget tools and reports

## Start with the budget workbook

Open the [budget workbook](../examples/annual-budget.xlsx). Enter a whole-dollar target in B4, up to the limit shown in G5, and pick a restaurant format in D4.

To compare with store sales, enter the year of your sales records in B6, monthly sales in B9:B20, and days open in C9:C20. Columns E to G show how your sales shares compare with Ontario's. Column I, `Ontario budget (CAD)`, splits the target using the provincial shares. The workbook rounds those shares first, so it can shift a dollar from one month to another compared with the command-line budget.

## Write an Ontario budget CSV

See the [Ontario budget example](../README.md#write-an-ontario-budget-csv) for the command.
The 12 allocations add up to the target in whole Canadian dollars.
In the CSV, `annual_budget_share` is the fraction assigned to each month and `allocated_cad` is the rounded budget.
Use `--series limited_service` for limited-service eating places.
The file name includes the format. A rerun in the same folder warns when it replaces that format's file.
Use `--output-dir output/ontario` to save the budget in a different folder.
Use `--details` to see the benchmark source and retrieval date.

Use `--region Canada` or a province name such as `--region "British Columbia"` to use the bundled Statistics Canada receipts for that region. The Prince Edward Island full-service median uses 2024 and 2025 because the two earlier years contain unpublished months.

```sh
python3 -m data_report --series full_service --annual-budget-cad 960000 --region Canada
```

The command writes `output/annual-budget-full_service-canada.csv`. Its January allocation is CAD 66,729.

### Use the latest year's sales shares

The default budget uses the median monthly sales pattern from 2022 to 2025 to reflect several years of provincial sales. Use `--prior-year` to split the target in proportion to each month's share of the selected region's sales in the latest complete year in the bundled data, 2025.

```sh
python3 -m data_report --series full_service --annual-budget-cad 960000 --prior-year
```

This writes `output/annual-budget-full_service-prior-year.csv`. The `source_year` column gives the year used to calculate `annual_budget_share`.

### Interpret the Ontario backtest

The 2024 check uses only 2022 and 2023 to set the seasonal shares. Each month's median is their average, so the full-service index of 42.0 during the January 2022 indoor dining restrictions gets half the weight in the January average. For full-service restaurants in 2024, the seasonal split had a slightly higher average error than an equal split across months.

The four comparisons cover two years (2024 and 2025) and two restaurant formats. Prior-year shares had the lowest average absolute error in monthly sales shares in each comparison. The smallest lead was 0.0011 percentage points over the seasonal split for limited-service restaurants in 2025. These results show how the methods split a known provincial annual total. Two years of province-wide results are too few to establish a better default for future budgets.

See the [retrospective allocation table](../examples/report.md#retrospective-allocation-checks-for-2024-and-2025).

## Write a store budget from POS sales

Put your point-of-sale (POS) records in a UTF-8 CSV with one row for each month of a calendar year. Total transactions by month. Use headers `month` (`YYYY-MM`) and `net_sales_cad` (before tax, at most two decimal places). Quote amounts that contain commas. The year's sales must be positive.

The month column also accepts `YYYYMM` such as `202501`, ISO month-end dates such as `2025-01-31`, and midnight timestamps such as `2025-01-31T00:00:00.000`. Use English labels such as `Jan 2025` or `Jan-25` (two-digit years mean 2000–2099), or month-end dates in month/day/year order such as `1/31/2025`. The same formats work in a separate opening schedule. Run the command from the checkout using the path to your CSV.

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

The share gap is store minus Ontario, in percentage points. The tool computes the gap before rounding the displayed shares. Each of the two budget columns adds up to the annual target.

The command recognizes common POS headers such as `Month` and `Net Sales` when the standard headers are absent and prints the columns it matched on standard error. Use `--month-column` and `--sales-column` to select other headers or resolve an ambiguous match.

```sh
python3 -m data_report.pos_budget examples/pos-month-labels.csv --series full_service --annual-budget-cad 960000
```

```csv
source_month,net_sales_cad,store_share_pct,ontario_share_pct,share_gap_pp,store_budget_cad,ontario_budget_cad
2025-01,61210.40,7.0782,6.9856,0.0926,67951,67061
```

Add `--region Canada` or a province name to compare the same store with that benchmark. A non-Ontario CSV identifies the region in `benchmark_region` and uses `benchmark_share_pct` and `benchmark_budget_cad`.

Use `--plan-year 2027` to add `budget_month`, `series`, `budget_gap_cad`, and `basis` to the CSV.
`source_month` still names the month in the POS file. `budget_gap_cad` is the store budget minus the Ontario budget.
Use `--details` to see how the tool calculates the store and Ontario shares. The explanation stays on screen. `> store-budget.csv` saves only the CSV.

For monthly totals without opening days, add `--prior-year` to compare the store with the latest complete year in the bundled benchmark. The `benchmark_source_year` column records that year alongside the store's `source_month`.

```sh
python3 -m data_report.pos_budget examples/pos-monthly-sales.csv --series full_service --annual-budget-cad 960000 --region "Prince Edward Island" --prior-year
```

```csv
source_month,net_sales_cad,store_share_pct,benchmark_share_pct,share_gap_pp,store_budget_cad,benchmark_budget_cad,benchmark_region,benchmark_source_year
2025-01,68420.75,6.3859,5.4684,0.9176,61305,52496,Prince Edward Island,2025
```

For a real dataset, [run the Austin beverage receipts example](case-austin-receipts.md#use-the-bundled-receipts).
Another worked case [compares Australia's cafe and restaurant sales with Ontario's](case-australia-cafes.md#run-the-budget).
See how [Hong Kong restaurant budgets shift when Lunar New Year moves](case-hong-kong-lunar-new-year.md).

## Budget by days open

Use `days_open` for the actual open days, or match the column name in your [monthly POS sales summary](https://squareup.com/help/ca/en/article/5381-in-app-summaries-and-reports) as shown below.

- Add a `planned_days` column to the POS file. The budget uses the year after the sales year unless you set `--plan-year`.
- Or pass a separate schedule with `--planned-days FILE`. The budget uses the year in that file's `month` column. If you set `--plan-year`, use the same year.

To reuse the open days from your sales records, leave out the plan. The budget then uses the sales year unless you set `--plan-year`.

Enter 0 days for a closure. The CSV shows day counts, daily sales rates, and a status for each month. The daily index columns show each rate as a percentage of its average.

A store that was closed for a whole month has no sales per open day for that month. If it reopens, the tool scales the selected region's daily rate to the store's past sales and flags the month as `ontario_fallback` for Ontario or `benchmark_fallback` for another region.

```sh
python3 -m data_report.pos_budget examples/pos-trading-days.csv --month-column "Report Month" --sales-column "Net Sales" --days-open-column "Trading Days" --series full_service --annual-budget-cad 960000
```

The opening message stays on screen. Add `> store-budget.csv` to save only the CSV.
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

The repository has the same synthetic data as two files. [pos-sales-days.csv](../examples/pos-sales-days.csv) holds the 2025 sales and trading days, and [pos-planned-days.csv](../examples/pos-planned-days.csv) holds the 2026 schedule. Run from the repository root.

```sh
python3 -m data_report.pos_budget examples/pos-sales-days.csv --series full_service --annual-budget-cad 960000 --planned-days examples/pos-planned-days.csv
```

The command produces the same CSV and terminal message as the example above.

A [schedule export](../examples/pos-planned-days-export.csv) can use `Report Month` and `Planned Open Days` when its `month` and `planned_days` headers are absent, respectively. Use whole day counts and leave unnamed columns empty. The export example produces the same CSV and terminal message.

```sh
python3 -m data_report.pos_budget examples/pos-sales-days.csv --series full_service --annual-budget-cad 960000 --planned-days examples/pos-planned-days-export.csv
```

```text
Split CAD 960,000 across 12 months for full-service restaurants using sales per open day.
```

## Budget several stores

Use one daily POS export and one opening plan for all stores. The [daily POS file](../examples/multi-location-pos.csv) and [opening plan](../examples/multi-location-plan.csv) are synthetic examples. The daily file has three sample dates per month per store. Use your full daily export for a budget.

The POS file needs `Business Date`, `Location`, `Net Sales (CAD)`, and `Trading Day`. It also accepts `Date` for `Business Date`, `Location ID` for `Location`, and `Net Sales` or `Net Sales CAD` for the sales column. Include records from all 12 months of one history year, with one row per store and date. Use `1` for an open day and `0` with zero sales for a closed day. A date with no row adds no open day. Enter nonnegative net sales before tax, with up to two decimal places. You can leave extra columns such as `Net Orders` in the export.

The plan needs `Location`, `Budget Month`, `Planned Open Days`, `Annual Target (CAD)`, and `Restaurant Format`. Use one row per store and month for all 12 months of one budget year. Repeat the whole-dollar target and format (`full_service` or `limited_service`) on each row for that store. Use `0` for a planned closure. Use the same store IDs in both files. Either file can use `Store ID` for the `Location` header.

Save the files as UTF-8 CSV. Header case and spacing can vary. Quote amounts with thousands separators, such as `"1,250.50"`. Use `YYYY-MM-DD`, `YYYY/MM/DD`, or month-first `M/D/YYYY` for dates. Convert the entire date column of a day-first export to `YYYY-MM-DD` before running. For example, the tool reads `02/11/2026` as February 11, so write November 2 as `2026-11-02`. A budget month can also use `YYYY-MM`. Blank rows are fine, and individual rows may omit empty cells under unnamed trailing headers.

```sh
python3 -m data_report.pos_budget examples/multi-location-pos.csv --location-plan examples/multi-location-plan.csv
```

```text
Split CAD 1,875,000 across 12 months for 2 stores using sales per open day.
Open output/location-budget.csv.
Open output/location-budget-annual.csv.
```

The first two monthly rows show store `NL-017`. It plans to open for 16 days in February during renovations. `Store minus Ontario (CAD)` is the store budget minus the Ontario budget.

```csv
Store ID,Budget month,Planned open days,Store budget (CAD),Ontario budget (CAD),Store minus Ontario (CAD),Restaurant format,Sales history month,Historical open days,Budget basis
NL-017,2027-01,27,86876,74254,12622,Full service,2025-01,3,Store sales per open day
NL-017,2027-02,16,45164,47877,-2713,Full service,2025-02,2,Store sales per open day
```

The annual CSV lists each store's target once, alongside the sums of both monthly budget columns.

```csv
Store ID,Annual target (CAD),Store budget (CAD),Ontario budget (CAD)
NL-017,1050000,1050000,1050000
```

Both budgets use the planned open days. If a store was closed for a whole month in the sales records, it has no sales per open day for that month. If the store plans to open that month, the tool scales Ontario's daily rate to the store's past sales. Each run recalculates all 12 months. Saving to the same path replaces the earlier CSV, including any manual edits.

When a combined export has no `Trading Day` column, use `Open/Closed` with `Open`, `Closed`, `1`, or `0` and leave unnamed columns empty. This command makes a sample with word statuses and runs the same monthly and annual budget.

```sh
sed -e '1s|Trading Day|Open/Closed|' -e 's/,1$/,Open/' -e 's/,0$/,Closed/' examples/multi-location-pos.csv > daily-status.csv
python3 -m data_report.pos_budget daily-status.csv --location-plan examples/multi-location-plan.csv
```

Use `--output budgets.csv` to save the monthly CSV as `budgets.csv` and the annual CSV alongside it as `budgets-annual.csv`. If your IDs have leading zeroes, set `Store ID` to Text before loading. See the [Excel CSV import steps](https://support.microsoft.com/en-us/excel/keeping-leading-zeros-and-large-numbers).

If you keep trading days in a separate ledger, [prepare a daily POS export in Power Query](pos-power-query.md).

## Compare two budgets for approval

Save each plan's monthly location budget with a different `--output` path. Both monthly CSVs must cover the same stores and all 12 months of the same year. Pass the original first, the adjusted one with `--compare-with`, and the review month with `--budget-month`.

The two bundled CSVs are synthetic budgets made from the daily POS sample above. Store `NL-017` goes from 24 to 16 planned open days in February. Run from the checkout.

```sh
python3 -m data_report.pos_budget examples/location-budget-original.csv --compare-with examples/location-budget-adjusted.csv --budget-month 2027-02
```

```text
The 2027-02 group budget falls by CAD 21,156, from CAD 116,683 to CAD 95,527.
Open output/location-budget-comparison.csv.
Annual targets stay the same and total CAD 1,875,000.
```

The CSV has one row per store for the selected `Period`. Sum `Change (CAD)` for the group change. It is adjusted minus original, in whole Canadian dollars.

```csv
Period,Store ID,Original (CAD),Adjusted (CAD),Change (CAD)
2027-02,NL-017,66320,45164,-21156
2027-02,NL-042,50363,50363,0
```

For a regular plan, the comparison checks each store's annual budget against its Ontario budget. For a revised plan, it checks the signed-off target. Import `Store ID` and `Period` as Text to keep leading zeroes and month labels.

Add `--include-open-days` to a CSV comparison to append `Original planned open days` and `Adjusted planned open days`. Both input budgets must have a whole-number `Planned open days` value for each store in the selected month and empty cells under any unnamed headers.

```sh
python3 -m data_report.pos_budget examples/location-budget-original.csv --compare-with examples/location-budget-adjusted.csv --budget-month 2027-02 --include-open-days
```

```csv
Period,Store ID,Original (CAD),Adjusted (CAD),Change (CAD),Original planned open days,Adjusted planned open days
2027-02,NL-017,66320,45164,-21156,24,16
```

Add `--output output/approval.md` to write a Markdown approval report. It shows the input file names and the review month above the tables. The report includes the group total, group changes in other months, and the annual target check. The store table shows matching planned open days as one count, such as `25` for `NL-042`. A change appears from original to adjusted, such as `24 → 16` for `NL-017`.

## Revise a budget after month close

Keep the budget amounts carried forward from month close and split each store's remaining target over its unlocked months. Here the two stores have closed January, and `NL-017` now plans to open for 16 days in February instead of 24. All four input files in this example are synthetic.

- Use the same [daily POS export](../examples/multi-location-pos.csv) and [opening plan](../examples/multi-location-plan.csv) as above. For a revision, the plan needs `Store ID` or `Location`, `Budget Month`, and `Planned Open Days`. You can include `Restaurant Format` for the Ontario rate used when a store reopens. The default format is `full_service`.
- Put each locked amount in the [closed budgets CSV](../examples/closed-months.csv) with `Store ID`, `Budget Month`, and `Closed Budget (CAD)`. List every month to carry forward, including zero amounts. An omitted store-month can be recalculated.
- Put one signed-off amount per store in the [annual targets CSV](../examples/annual-targets.csv) with `Store ID` and `Annual Target (CAD)`. The targets come from this file even if the plan also contains a target column. Enter both closed budgets and targets in whole Canadian dollars.

The inputs accept the same header spacing, date formats, and quoted thousands separators as the multi-store command. The remaining budget uses each unlocked month's historical sales per open day times its planned open days. Leftover whole dollars go to months with the largest fractional amounts, with earlier months first in a tie.

```sh
python3 -m data_report.pos_budget examples/multi-location-pos.csv --location-plan examples/multi-location-plan.csv --closed-months examples/closed-months.csv --annual-targets examples/annual-targets.csv
```

```text
Kept 2 closed store-month budgets. All 2 stores match annual targets totaling CAD 1,875,000.
Open output/location-budget-revision.csv.
Open output/location-budget-revision-annual.csv.
```

### Import the monthly and annual CSVs

The monthly CSV has one row per store and month, including months with zero budgets. Sum `Store budget (CAD)` to get your group total. In Excel, import `Store ID` and `Budget month` as Text to keep leading zeroes and `YYYY-MM`.

```csv
Store ID,Budget month,Status,Planned open days,Store budget (CAD)
NL-017,2027-01,Locked,27,85047
NL-017,2027-02,Revised,16,45250
```

The annual CSV has one row per store. It lists the signed-off target and the sum of the monthly budgets in whole Canadian dollars.

```csv
Store ID,Annual target (CAD),Store budget (CAD)
NL-017,1050000,1050000
NL-042,825000,825000
```

Use `--output budgets.csv` to choose the monthly path. The annual CSV will be `budgets-annual.csv` in the same folder. Keep both CSVs together with matching names so the comparison can verify the revised annual totals. For a single Markdown handoff with inputs and units above both tables, use `--output output/revision.md` instead.

To review February against the approved budget, pass the revised monthly CSV to the comparison command.

```sh
python3 -m data_report.pos_budget examples/location-budget-original.csv --compare-with output/location-budget-revision.csv --budget-month 2027-02 --output output/revision-approval.md
```

```text
The 2027-02 group budget falls by CAD 21,070, from CAD 116,683 to CAD 95,613.
Open output/revision-approval.md.
Annual targets stay the same and total CAD 1,875,000.
```

To combine January actuals with the approved and revised budgets in Excel, [build a month-close table in Power Query](pos-power-query.md#build-a-month-close-table).

## Build a month-close handoff

Compare the month with the approved budget, then see the next month's revision and each store's sales still needed to meet its annual target. This example closes January 2027 for two sample stores. All inputs are synthetic. First, create the revised monthly CSV using the sample locked budgets.

```sh
python3 -m data_report.pos_budget examples/multi-location-pos.csv --location-plan examples/multi-location-plan.csv --closed-months examples/closed-months.csv --annual-targets examples/annual-targets.csv --output output/month-close-revised.csv
```

Run one command to write the handoff.

```sh
python3 -m data_report.pos_budget examples/month-close-actuals.csv --store-roster examples/month-close-stores.csv --approved-budget examples/location-budget-original.csv --revised-budget output/month-close-revised.csv --annual-targets examples/annual-targets.csv --close-month 2027-01
```

```text
The 2027-01 group sales were CAD 61.71 above the approved budget.
Open output/month-close.csv.
```

```csv
Close month,Store ID,Store name,Actual sales (CAD),Approved budget (CAD),Actual minus approved (CAD),Next month approved (CAD),Next month revised (CAD),Sales year to date (CAD),Budget left after close (CAD),Sales needed for annual target (CAD)
2027-01,NL-017,Sample Store A,84251.03,85047.00,-795.97,66320.00,45250.00,84251.03,964953.00,965748.97
2027-01,NL-042,Sample Store B,59604.68,58747.00,857.68,50363.00,50363.00,59604.68,766253.00,765395.32
```

- Use a [daily POS export](../examples/month-close-actuals.csv) with `Location ID`, `Date`, and `Net Sales`. `Store ID` or `Location`, `Business Date`, and `Net Sales (CAD)` or `Net Sales CAD` also work. Include one row per recorded store and date, with net sales before tax in CAD to the cent. Recover blank sales from the POS and enter zero only for confirmed zero sales. Include actuals from January through the close month, with a zero row for any month without sales. The tool ignores sales after close and sales from other years. A minus sign or parentheses marks a daily net refund.
- Use a [store roster](../examples/month-close-stores.csv) with `Store ID` and `Store name`. The [annual targets](../examples/annual-targets.csv) select the stores to report. Use `Store ID` and `Annual target (CAD)` for these signed-off whole-dollar totals.
- Both budgets need `Store ID`, `Budget month`, and `Store budget (CAD)`. Include the close and following month in the approved file and all 12 months of the close year in the revised file. The revised budgets through December must add up to each store's signed-off target. The tool treats revised rows through close as frozen and checks the label when the file has `Status` (`Locked`) or `Calendar basis` (`Locked budget`). For a December close, include the following January in both budget files under the same header.

Budget left after close subtracts the frozen amounts in the revision from the target. Sales needed for annual target subtracts year-to-date actual sales from the target. A negative value there means the store has already reached the target.

Use the same [CSV and date formats as the multi-store budget](#budget-several-stores). Convert the entire date column of a day-first POS export to `YYYY-MM-DD`. Import `Store ID` as Text in Excel to retain leading zeroes. Use `--output output/month-close.md` for one Markdown handoff with the input file names and the reporting month above the table.

For [posted monthly sales](../examples/month-close-ledger.csv), use `Month` with one sales total per store and month. Use `YYYY-MM` or a month-end date such as `2027-01-31`, and leave unnamed columns empty. The tool reads `Month` when neither `Business Date` nor `Date` is present.

```sh
python3 -m data_report.pos_budget examples/month-close-ledger.csv --store-roster examples/month-close-stores.csv --approved-budget examples/location-budget-original.csv --revised-budget output/month-close-revised.csv --annual-targets examples/annual-targets.csv --close-month 2027-01 --output output/month-close-ledger.md
```

```text
The 2027-01 group sales were CAD 518.77 below the approved budget.
Open output/month-close-ledger.md.
```

Use `Posting Period` for a monthly ledger export such as the [sample posted sales](../examples/month-close-posting-period.csv), with one CAD net sales total per location and calendar month and period labels such as `Jan 2027`. The tool uses `Posting Period` only when `Business Date`, `Date`, and `Month` are absent.

```sh
python3 -m data_report.pos_budget examples/month-close-posting-period.csv --store-roster examples/month-close-stores.csv --approved-budget examples/location-budget-original.csv --revised-budget output/month-close-revised.csv --annual-targets examples/annual-targets.csv --close-month 2027-01 --output output/month-close-posted.md
```

```text
The 2027-01 group sales were CAD 1,275.56 below the approved budget.
Open output/month-close-posted.md.
```

## Budget a renovation by date

Use a dated calendar when two schedules with the same number of open days have a different mix of weekdays. The [synthetic renovation calendar](../examples/renovation-calendar.csv) keeps 16 days open at `NL-017` in February 2027. It closes for renovation from February 8 through 16. The existing monthly plan also allows 16 open days.

```sh
python3 -m data_report.pos_budget examples/multi-location-pos.csv --location-plan examples/multi-location-plan.csv --location-calendar examples/renovation-calendar.csv
```

```text
Dated plans changed 12 store-month budgets. All 2 stores match annual targets totaling CAD 1,875,000.
Open output/location-budget-calendar.csv.
```

```csv
Store ID,Budget month,Planned open days,Store budget (CAD),Change from monthly plan (CAD),Calendar basis
NL-017,2027-01,27,86891,15,Monthly opening plan
NL-017,2027-02,16,44993,-171,"Weekday rates for 3 of 16 open days, month average for 13. Closed on days 7-16, 21, 28"
```

Use `Store ID`, `Date`, and `Open/Closed` in the dated file. Use `Open` and `Closed` or `1` and `0`. Give every date of each store-month you want to change. The other months use the existing monthly plan.
You can use the ledger layout `Location ID,Date,Status` for a dated plan. The command reads `Status` when neither `Open/Closed` nor `Trading Day` is present.

Dated plans also accept ISO midnight timestamps without a time zone, such as `2027-02-01T00:00:00.000`, with any unnamed columns left empty. This example exports the sample calendar in that format.

```sh
sed -E '2,$s/,([0-9-]+),/,\1T00:00:00.000,/' examples/renovation-calendar.csv > renovation-timestamps.csv
python3 -m data_report.pos_budget examples/multi-location-pos.csv --location-plan examples/multi-location-plan.csv --location-calendar renovation-timestamps.csv
```

The POS history can use the same daily headers as the month-close command. If any row has zero net sales, add a `Trading Day` or `Open/Closed` column and mark each row as `Open` or `Closed` (`1` or `0`). Include a zero-sales row marked closed for any fully closed history month. If every row has positive sales, the opening status column is optional and each row counts as one open day by default.

Each planned open date uses the store's historical average for the same calendar month and weekday. If that weekday has no history, the tool uses the store's average across all open days in that month. A reopening uses the scaled Ontario rate when the historical month had no open days. The tool splits the annual target across all months using those weights. The change column compares with the same monthly plan before adding the dated calendar. The calendar basis names closed dates by day of the budget month. The command warns if an unlocked month with planned open days receives a CAD 0 budget.

Use `--closed-months` and `--annual-targets` together to keep frozen budgets and redistribute the remaining target. The tool applies dates only to unlocked months. It marks frozen rows `Locked budget`. Pass the calendar CSV as `--revised-budget` for a [month-close handoff](#build-a-month-close-handoff). Use `--output output/calendar-review.md` to save one Markdown report.

### Compare this week's calendar with last week's

Keep both dated budget CSVs and pass them to `--compare-with` in order, oldest first. The annual check recovers each monthly plan amount by subtracting `Change from monthly plan (CAD)` from `Store budget (CAD)`, checks that both plans balance for each store, and compares the targets in the two files.

After running the example above, make a sample ledger export that reopens February 7 and compare the two budgets.

```sh
sed -e '1s|Open/Closed|Status|' -e 's/2027-02-07,Closed/2027-02-07,Open/' examples/renovation-calendar.csv > output/renovation-updated.csv
python3 -m data_report.pos_budget examples/multi-location-pos.csv --location-plan examples/multi-location-plan.csv --location-calendar output/renovation-updated.csv --output output/renovation-updated-budget.csv
python3 -m data_report.pos_budget output/location-budget-calendar.csv --compare-with output/renovation-updated-budget.csv --budget-month 2027-02 --output output/renovation-approval.md
```

```text
Dated plans changed 12 store-month budgets. All 2 stores match annual targets totaling CAD 1,875,000.
Open output/renovation-updated-budget.csv.
The 2027-02 group budget rises by CAD 2,752, from CAD 95,356 to CAD 98,108.
Open output/renovation-approval.md.
Annual targets stay the same and total CAD 1,875,000.
```

## Read or rebuild the report

![Ontario's monthly sales indices are lowest in February for both restaurant formats. Full service peaks in December and limited service peaks in August.](../examples/seasonal-profile.png)

An index of 100 is the average month of the same year. The shaded range spans 2022–2025. See the [full report](../examples/ontario-restaurant-seasonality.pdf), [one-page summary](../examples/summary.pdf), or [chart data](../examples/chart-data.md). Install [uv](https://docs.astral.sh/uv/) to rebuild the report.

To read the report offline, download either PDF above.

```sh
uv run --locked python -m data_report --report --snapshot
```

The build prints these lines to standard output.

```text
Built the Ontario sales report for 2022 to 2025.
Open output/latest.json to find the report files.
```

Use `--report` to build the reports and supporting tables. With `--snapshot`, the report uses the bundled data. Omitting `--snapshot` downloads the current Statistics Canada table to pick up revisions to the same 2022–2025 observations. The budget commands always use the bundled years.
