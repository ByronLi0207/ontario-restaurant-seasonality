# Budget for a Lunar New Year that moves between months

A Hong Kong restaurant manager planning banquets can compare two years to see how much of the sales budget to put in January and February.
Lunar New Year's Day fell on [February 10 in 2024](https://www.labour.gov.hk/eng/news/latest_holidays2024.htm) and [January 29 in 2025](https://www.labour.gov.hk/eng/news/latest_holidays2025.htm).

The [Hong Kong Census and Statistics Department, Table 625-68004](https://data.gov.hk/en-data/dataset/hk-censtatd-tablechart-625-68004), reports monthly receipts for Chinese restaurants in Hong Kong in millions of Hong Kong dollars. The download was 2.1 MB on December 11, 2026.
The Government of the Hong Kong Special Administrative Region owns the data. Its [statistical data terms](https://www.censtatd.gov.hk/en/page_31.html) allow reuse with credit and disclosure of changes.

## Prepare the input and run the budgets

Set up the [checkout](../README.md#run-from-a-checkout) and run these commands from its root.
The script selects the Chinese restaurant receipts and keeps the source's `YYYYMM` month labels.
It converts the receipts to CAD using one [Bank of Canada annual rate](https://www.bankofcanada.ca/rates/exchange/annual-average-exchange-rates/) per year. A million HKD is CAD 175,500 in 2024 and CAD 179,300 in 2025. The common rate keeps each year's monthly shares the same.

```sh
mkdir -p output/hk-receipts-case
cd output/hk-receipts-case
curl -fsSL --max-filesize 20000000 'https://www.censtatd.gov.hk/api/get.php?id=625-68004&lang=en&full_series=1' -o hk-receipts.json
python3 - <<'PY'
import csv, json
with open('hk-receipts.json', encoding='utf-8') as source:
    rows = json.load(source)['dataSet']
receipts = [r for r in rows if r['freq'] == 'M' and r['REST_GRP'] == 1 and r['sv'] == 'VAL_RR']
for year, cad_per_million in [('2024', 175500), ('2025', 179300)]:
    with open(f'hk-{year}.csv', 'w', encoding='utf-8', newline='') as target:
        writer = csv.writer(target)
        writer.writerow(['month', 'net_sales_cad'])
        writer.writerows((r['period'], r['figure'] * cad_per_million) for r in receipts if r['period'].startswith(year))
PY
cd ../..
for year in 2024 2025; do
  python3 -m data_report.pos_budget "output/hk-receipts-case/hk-$year.csv" \
    --series full_service --annual-budget-cad 1200000 > "output/hk-receipts-case/hk-$year-budget.csv"
  sed -n '1,3p' "output/hk-receipts-case/hk-$year-budget.csv"
done
```

The example uses the same CAD 1,200,000 annual target for both years.
Each CSV has all 12 months. The command shows January and February from each file.

```csv
source_month,net_sales_cad,store_share_pct,ontario_share_pct,share_gap_pp,store_budget_cad,ontario_budget_cad
2024-01,608458500.00,8.7484,6.9856,1.7629,104981,83827
2024-02,608809500.00,8.7535,6.8745,1.8790,105042,82494
source_month,net_sales_cad,store_share_pct,ontario_share_pct,share_gap_pp,store_budget_cad,ontario_budget_cad
2025-01,637949400.00,9.2473,6.9856,2.2618,110968,83827
2025-02,541306700.00,7.8464,6.8745,0.9720,94157,82494
```

## Read the result

Here `net_sales_cad` holds monthly receipts for Hong Kong's Chinese restaurant sector converted to CAD, `store_share_pct` is each month's percentage of the year's receipts, and `store_budget_cad` is the resulting monthly budget in CAD.
You can skip `share_gap_pp` when comparing the two Hong Kong budgets because it measures the difference from the same Ontario full-service benchmark in percentage points.
Using 2025 receipts puts CAD 5,987 more in January and CAD 10,885 less in February than using 2024 receipts.
The two months together get CAD 210,023 with the 2024 split and CAD 205,125 with the 2025 split. The combined budget moves less than February alone.
The data cover all receipts for the restaurant category. The tool cannot isolate banquet sales or measure how much the holiday changed sales.
