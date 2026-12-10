# Budget from an Austin restaurant's beverage receipts

A restaurant beverage manager can ask how a flat annual target would split using last year's receipts or Ontario's full-service sales pattern.
These are one Austin restaurant's 2025 reported liquor, wine, beer and cover receipts from the [Texas Comptroller's Mixed Beverage Gross Receipts dataset](https://data.texas.gov/dataset/Mixed-Beverage-Gross-Receipts/naix-2893).
The 468-byte extract was downloaded on 2026-12-10. The [Comptroller's policy](https://comptroller.texas.gov/about/policies/privacy.php) identifies published information as public domain.

## Prepare the input

Start one directory above the checkout. The download selects the restaurant's permit and reporting year.

```sh
mkdir austin-case
cd austin-case
curl -fsSG https://data.texas.gov/resource/naix-2893.csv \
  --data-urlencode '$select=obligation_end_date_yyyymmdd,total_receipts' \
  --data-urlencode "\$where=tabc_permit_number='MB200141187' AND date_extract_y(obligation_end_date_yyyymmdd)=2025" \
  --data-urlencode '$order=obligation_end_date_yyyymmdd' -o austin-usd.csv
LC_ALL=C awk -F, 'BEGIN { print "month,net_sales_cad" }
  NR > 1 { gsub(/"/, ""); printf "%s,%.2f\n", $1, $2 * 1.3978 }' \
  austin-usd.csv > austin-2025-cad.csv
```

The conversion uses the [Bank of Canada 2025 annual average](https://www.bankofcanada.ca/rates/exchange/annual-average-exchange-rates/) of CAD 1.3978 per USD for every month. The common rate preserves the relative shares apart from cent rounding.
The [prepared CSV](../examples/austin-2025-cad.csv) contains the converted receipts and the original month-end timestamps. To reuse it, copy it into `austin-case`.

## Run the budget

Use the converted annual receipts rounded to whole dollars as the example target.

```sh
PYTHONPATH=../ontario-restaurant-seasonality python3 -m data_report.pos_budget austin-2025-cad.csv \
  --series full_service --annual-budget-cad 3549006 > austin-budget.csv
cat austin-budget.csv
```

### Use the bundled receipts

Run this command from the repository root.

```sh
python3 -m data_report.pos_budget examples/austin-2025-cad.csv --series full_service --annual-budget-cad 3549006
```

Both commands show the same CSV.

```csv
source_month,net_sales_cad,store_share_pct,ontario_share_pct,share_gap_pp,store_budget_cad,ontario_budget_cad
2025-01,280502.12,7.9037,6.9856,0.9181,280502,247918
2025-02,279758.49,7.8827,6.8745,1.0082,279758,243976
2025-03,326727.36,9.2062,8.0411,1.1650,326727,285380
2025-04,308590.91,8.6951,7.8633,0.8318,308591,279070
2025-05,319640.52,9.0065,8.7056,0.3009,319641,308962
2025-06,281943.25,7.9443,8.9701,-1.0258,281943,318349
2025-07,268237.82,7.5581,8.8726,-1.3145,268238,314889
2025-08,317943.59,8.9587,9.0621,-0.1034,317944,321614
2025-09,269027.58,7.5804,8.4701,-0.8897,269028,300605
2025-10,318118.31,8.9636,8.3576,0.6059,318118,296614
2025-11,276175.93,7.7818,8.3399,-0.5581,276176,295982
2025-12,302339.95,8.5190,9.4575,-0.9385,302340,335647
```

Run `python3 -m data_report.pos_budget --help` to see all options. The help includes these budget inputs.

```text
  --series {full_service,limited_service}
                        Ontario restaurant format.
  --annual-budget-cad ANNUAL_BUDGET_CAD
                        Target in whole CAD dollars.
```

`net_sales_cad` holds the converted beverage and cover receipts in this case.
March had the largest receipt share, 9.2062%. The two March budgets are CAD 326,727 using the outlet's receipts and CAD 285,380 using Ontario's pattern.
July had the smallest receipt share, 7.5581%. Its share was 1.3145 percentage points below Ontario's.

The benchmark uses total full-service restaurant sales across Ontario. The Texas filings cover only beverage and cover receipts at one location.
The tool cannot use these records to assess food sales, sales per open day, or the reasons for the monthly gaps.
