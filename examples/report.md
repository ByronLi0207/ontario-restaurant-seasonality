# Ontario restaurant sales seasonality

A four-year benchmark for budgeting and scheduling. January 2022 to December 2025.
Data retrieved 2026-12-01 (UTC).
[One-page summary](summary.pdf) · [Full PDF](ontario-restaurant-seasonality.pdf) · [Chart data](chart-data.md)

## 1. Overview

Use provincial history to pick months to stress-test against your store's sales, purchases and staffing needs. Monthly index 100 represents the average month within that year. Each median uses the same calendar month in four years.

| Format | Lowest month | Low | Highest month | High | Spread (points) |
| --- | --- | --- | --- | --- | --- |
| Full-service | February | 82.8 | December | 113.9 | 31.1 |
| Limited-service | February | 83.7 | August | 108.3 | 24.6 |

## 2. Market context

Annual nominal sales in current Canadian dollars include changes in prices, business mix and sales activity. Comparing each month with its own year makes the analysis less sensitive to differences in yearly totals.

| Year | Full-service (CAD billions) | Limited-service (CAD billions) |
| --- | --- | --- |
| 2022 | 13.41 | 15.71 |
| 2023 | 15.23 | 17.44 |
| 2024 | 15.37 | 18.30 |
| 2025 | 15.85 | 19.21 |

[Figure 1: all 48 monthly sales values for each format](chart-data.md#figure-1-nominal-monthly-sales).

## 3. Monthly seasonality

![Monthly median index lines and observed ranges for Ontario full-service and limited-service restaurants, with January 2022 marked for full-service.](seasonal-profile.png)

The solid and dashed lines show monthly median indices. The bands span the observed minimum and maximum in the four years. The [chart table](chart-data.md#figure-2-monthly-index-medians-and-ranges) lists each month's median and range.

For limited service, the highest median nominal monthly sales occurred in July. The highest monthly median index occurred in August. It led July by 0.24 index points.

Limited-service monthly indices for the two leading months. Values are shown to six decimal places.

| Period | July index | August index |
| --- | --- | --- |
| 2022 | 109.814457 | 108.625426 |
| 2023 | 108.310033 | 107.535068 |
| 2024 | 107.780586 | 108.118891 |
| 2025 | 107.757265 | 108.449013 |
| Four-year median | 108.045310 | 108.283952 |

## 4. Calendar-day sensitivity

The daily index compares a month's sales per calendar day with the same year's sales per calendar day, with 100 marking the yearly average. This reduces the effect of month length. Calendar days include weekends, holidays and closures. Operators can use their own days open for staffing decisions. The highest limited-service median per-day index occurred in June.

| Format | Lowest month | Low | Highest month | High | Spread (points) |
| --- | --- | --- | --- | --- | --- |
| Full-service | January | 82.6 | December | 111.7 | 29.1 |
| Limited-service | January | 86.3 | June | 107.0 | 20.8 |

[Figure 3: the monthly and per-calendar-day index comparisons](chart-data.md#figure-3-monthly-and-per-calendar-day-median-indices).

## 5. Operating example

With a CAD $80,000 full-service baseline month, multiply the baseline by the month's unrounded index divided by 100. The observed-index scenarios apply the historical minimum and maximum in the same way.

| Month | Median index (rounded) | Median case (CAD) | Observed-index cases (CAD) |
| --- | --- | --- | --- |
| February | 82.8 | $66,212 | $58,187 to $71,804 |
| December | 113.9 | $91,090 | $89,638 to $93,193 |

For a fixed annual amount, divide each monthly median by the sum of all 12 monthly medians and multiply by the annual amount. The [annual budget CSV](annual-budget.csv) allocates CAD $960,000 for each format. It distributes leftover dollars by largest remainder and resolves tied remainders in calendar order.

Check the pattern against your own sales and days open. Use card settlement dates, fees, opening cash and dated expenses to estimate cash available. The [summary](summary.pdf) includes a dated example.

## 6. Data and methods

- The analysis uses 96 published nominal sales observations, one for each Ontario format and month. Special food services and drinking places fall outside this scope.
- The monthly index is 100 times monthly sales divided by that format's average month in the same year.
- The daily index is 100 times the month's sales per calendar day divided by sales per calendar day for that format and year.
- The profile uses the median, minimum and maximum of the four yearly indices for each month. Rankings use exact ratios and retain ties. Worked scenarios select the first tied month in calendar order.
- Published quality counts: A: 96. Publication symbols: preliminary 0, revised 0.

[Monthly sales and indices](monthly-sales.csv) · [Seasonal profiles](seasonal-profile.csv) · [All annual and omission rankings](seasonal-ranks.csv)

## 7. Interpretation and sources

The full-service January 2022 monthly index was 42.0. Its January median was 84.1 across four years and 84.2 when 2022 was omitted. Ontario eased indoor dining restrictions at the end of January 2022. The provincial change may reflect several factors. Annual scaling retains within-year shifts such as the January 2022 drop.

The table recalculates the indices' monthly medians with one year omitted. It retains ties.

| Year omitted | Full-service monthly low | Limited-service monthly high | Full-service daily low | Limited-service daily low | Limited-service daily high |
| --- | --- | --- | --- | --- | --- |
| 2022 | February | August | January | January | June |
| 2023 | February | August | January | January | June |
| 2024 | February | August | January | January | June |
| 2025 | January | July | January | January | June |

### Retrospective allocation checks for 2024 and 2025

For each held-out year, the seasonal allocation uses the median monthly indices from 2022 through the previous year, normalized to sum to 100%. The prior-year allocation repeats the previous year's actual sales shares. The calendar-day allocation assigns each month its share of the held-out year's calendar days, including leap days. The equal-month allocation assigns one twelfth to each month.

The table gives the mean absolute error over 12 months, in percentage points, against the province's actual monthly shares of sales in each held-out year. The lowest errors are chosen before rounding, with exact ties retained.

| Held-out year | Format | Seasonal | Prior year | Calendar days | Equal months | Lowest error |
| --- | --- | --- | --- | --- | --- | --- |
| 2024 | Full-service | 0.4942 | 0.2137 | 0.4645 | 0.4930 | Prior year |
| 2024 | Limited-service | 0.1124 | 0.0812 | 0.4916 | 0.5372 | Prior year |
| 2025 | Full-service | 0.1776 | 0.1370 | 0.5308 | 0.6048 | Prior year |
| 2025 | Limited-service | 0.1029 | 0.1018 | 0.4287 | 0.4748 | Prior year |

The two retrospective checks use the same published data vintage retrieved 2026-12-01 (UTC). Later revisions can affect historical sales. The comparison evaluates how to split a known annual total. Store-level forecasting needs separate validation.

The observed range describes the four study years. It gives no calibrated coverage for future sales. The calculation uses the complete sales history for each study year. Prices, regional demand, business mix, opening days and revisions can make a store's sales differ from the provincial benchmark. Use local records and costs when setting an operating budget.

- [Statistics Canada table 21-10-0019-01](https://doi.org/10.25318/2110001901-eng)
- [Statistics Canada survey methodology](https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&Id=1533050)
- [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence)
- [Ontario January 2022 public health measures](https://news.ontario.ca/en/release/1001451/ontario-outlines-steps-to-cautiously-and-gradually-ease-public-health-measures)
- [Data retrieval details and source hashes](provenance.json)

Adapted from Statistics Canada, Monthly survey of food services and drinking places (Table 21-10-0019-01), January 2022 to December 2025. This does not constitute an endorsement by Statistics Canada of this product.
