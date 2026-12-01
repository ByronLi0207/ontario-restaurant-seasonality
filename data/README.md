# Release data

This snapshot contains 96 monthly observations for Ontario from January 2022
through December 2025. Statistics Canada reports both series in thousands of
current Canadian dollars. Values and quality grades are dimension-selected
and transcribed without rescaling.

| CSV column | Meaning |
| --- | --- |
| `reference_month` | Calendar month, `YYYY-MM` |
| `series` | `full_service` (NAICS 722511, vector v42170623) or `limited_service` (NAICS 722512, vector v42170625) |
| `receipts_cad_thousands` | Unadjusted receipts in nominal CAD thousands |
| `quality` | Published Statistics Canada quality grade. All 96 records in this extract are A (excellent). |

`snapshot.json` records the UTC retrieval date and SHA-256 digests of the
official ZIP and the normalized CSV. The upstream table is revised. A live
download can legitimately differ, even within this fixed historical period.

Source: Statistics Canada, Monthly survey of food services and drinking
places (Table 21-10-0019-01), January 2022 to December 2025. Reproduced
and distributed on an "as is" basis with the permission of Statistics Canada.

[Official table](https://doi.org/10.25318/2110001901-eng) |
[English CSV archive](https://www150.statcan.gc.ca/n1/tbl/csv/21100019-eng.zip) |
[Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence)
