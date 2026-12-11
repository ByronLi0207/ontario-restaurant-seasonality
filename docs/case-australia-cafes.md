# Budget with Australia's cafe and restaurant sales

A Canadian restaurant group planning a cafe in Australia can ask whether Ontario's monthly pattern fits there.
The data are Australia's 2024 monthly turnover for cafes, restaurants and catering services, original series, from the [Australian Bureau of Statistics Retail Trade release](https://www.abs.gov.au/statistics/industry/retail-and-wholesale-trade/retail-trade-australia).
The 747-byte extract was downloaded from the ABS Data API on 2026-12-11. The series ends in June 2025, so 2024 is the latest full year. ABS data are under [Creative Commons Attribution 4.0](https://www.abs.gov.au/website-privacy-copyright-and-disclaimer). Source: Australian Bureau of Statistics, Retail Trade, Australia.

## Prepare the input

Start one directory above the checkout. The download selects current-price turnover, original series, for all of Australia.

```sh
mkdir australia-case
cd australia-case
curl -fsS 'https://data.api.abs.gov.au/rest/data/ABS,RT,1.0.0/M1.14.10.AUS.M?startPeriod=2024-01&endPeriod=2024-12&format=csv' -o abs-cafes-2024.csv
echo month,net_sales_cad > australia-2024-cad.csv
LC_ALL=C awk -F, 'NR > 1 { printf "%s,%.2f\n", $7, $8 * 1000000 * 0.9035 }' abs-cafes-2024.csv | sort >> australia-2024-cad.csv
```

ABS reports AUD millions. The conversion uses the [Bank of Canada 2024 annual average](https://www.bankofcanada.ca/rates/exchange/annual-average-exchange-rates/) of CAD 0.9035 per AUD for every month, so the monthly shares do not change.
The [prepared CSV](../examples/australia-2024-cad.csv) holds the converted turnover. To reuse it, copy it into `australia-case`.

## Run the budget

The example target is CAD 1,200,000 for one cafe.

```sh
PYTHONPATH=../ontario-restaurant-seasonality python3 -m data_report.pos_budget australia-2024-cad.csv \
  --series full_service --annual-budget-cad 1200000 > australia-budget.csv
cat australia-budget.csv
```

From the repository root, the bundled file gives the same CSV:

```sh
python3 -m data_report.pos_budget examples/australia-2024-cad.csv --series full_service --annual-budget-cad 1200000
```

```csv
source_month,net_sales_cad,store_share_pct,ontario_share_pct,share_gap_pp,store_budget_cad,ontario_budget_cad
2024-01,2930502250.00,7.9339,6.9856,0.9483,95206,83827
2024-02,2819462100.00,7.6332,6.8745,0.7588,91599,82494
2024-03,3036573150.00,8.2210,8.0411,0.1799,98653,96494
2024-04,3028441650.00,8.1990,7.8633,0.3357,98388,94360
2024-05,3081477100.00,8.3426,8.7056,-0.3630,100111,104467
2024-06,2877647500.00,7.7908,8.9701,-1.1793,93489,107641
2024-07,3043439750.00,8.2396,8.8726,-0.6330,98876,106471
2024-08,3121773200.00,8.4517,9.0621,-0.6104,101421,108745
2024-09,3122947750.00,8.4549,8.4701,-0.0152,101459,101641
2024-10,3184656800.00,8.6220,8.3576,0.2643,103463,100292
2024-11,3235523850.00,8.7597,8.3399,0.4198,105116,100078
2024-12,3454170850.00,9.3516,9.4575,-0.1059,112219,113490
```

## Read the result

Australia's months are flatter than Ontario's. The shares run from 7.63% in February to 9.35% in December.
June is Australia's winter. Its share was 1.18 percentage points below Ontario's, the largest gap. The two June budgets are CAD 93,489 and CAD 107,641. January is Australia's summer holiday. Its share was 0.95 points above Ontario's.
For a cafe in Australia, the Australian pattern is the better starting point. Ontario's pattern would budget about CAD 14,000 more for June.

The ABS figures are national totals across all cafes and restaurants. They include price changes and a 29-day February. The tool cannot use them to set a single cafe's budget by city, or to explain the gaps.
