# Ontario Restaurant Sales Seasonality

A reproducible analysis of when full-service restaurants and limited-service eating places in Ontario record their strongest and weakest monthly sales.

Owners and managers can use the provincial patterns as a starting point for seasonal staffing, purchasing, and cash-flow planning. The report covers four complete calendar years (2022 through 2025) using unadjusted nominal sales from Statistics Canada.

![Monthly sales seasonality in Ontario by restaurant format](examples/seasonal-profile.png)

In the release snapshot retrieved on December 1, 2026, February had the lowest median monthly sales index for both formats (82.8 for full-service and 83.7 for limited-service, where 100 is the same year's average month). December led for full-service (113.9). For limited-service, August (108.3) led July by just 0.24 index points, and each month ranked first in two of the four years. Leaving out 2025 shifts the limited-service peak to July and the full-service low to January. January is the lowest month for both formats on a per-calendar-day basis even when any one of the four years is left out. Use monthly totals for cash-flow planning and the per-day comparison to gauge the effect of month length.

- [Full report (PDF)](examples/ontario-restaurant-seasonality.pdf)
- [One-page summary (PDF)](examples/summary.pdf)
- [Chart data (CSV)](examples/seasonal-profile.csv)
- [Source metadata and hashes (JSON)](examples/provenance.json)
- [Portfolio description](examples/portfolio.md)

## Installation and quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and use Python 3.9 through 3.13. Rebuild the release examples from the bundled snapshot with one command from the repository root:

```sh
uv run --locked python -m data_report --snapshot
```

The first run installs the locked dependencies. Snapshot builds use the included data slice.

## Refresh from Statistics Canada

Run the same command without `--snapshot` to download the current public table and rebuild the report for the same 2022–2025 window:

```sh
uv run --locked python -m data_report
```

The live download requires internet access. Both modes run without a Statistics Canada account, API key, or GPU.

## Generated files

Each successful build writes a complete generation under `output/runs/<id>/` and prints its location. Open `output/latest.json` and resolve the `generation` path relative to `output/` to find the latest complete set. The pointer updates after all six files are ready. Earlier generations remain available for comparison.

| File within a generation | Contents |
| --- | --- |
| `pdf/ontario-restaurant-seasonality.pdf` | Full report |
| `pdf/summary.pdf` | One-page brief for a general audience |
| `seasonal-profile.png` | Monthly comparison chart |
| `monthly-sales.csv` | Selected monthly sales estimates and indices |
| `seasonal-profile.csv` | Calculated seasonal profiles |
| `provenance.json` | Input source, retrieval date, quality counts, and SHA-256 hashes |

Use `--output-dir PATH` to send the generated files to another directory.

## Data and limitations

The analysis uses the unadjusted Ontario series for full-service restaurants and limited-service eating places in [Statistics Canada Table 21-10-0019-01](https://doi.org/10.25318/2110001901-eng). These are provincial sales totals in current Canadian dollars. They combine effects such as price changes, trading days, and changes in the mix or number of outlets. The historical profiles describe typical months in the selected years. Use local sales and cost records to set operating targets.

The report includes the method and interpretation notes. Statistics Canada may revise published values over time. Use snapshot mode to reproduce the release data vintage. The code is MIT-licensed. Source data are governed by the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence). See the [data notes](data/README.md) for provenance and redistribution terms.

Adapted from Statistics Canada, Monthly survey of food services and drinking places, Table 21-10-0019-01, January 2022 to December 2025. This does not constitute an endorsement by Statistics Canada of this product.

## Tests and citation

Run the test suite with `uv run --locked pytest -q`. See [CONTRIBUTING.md](CONTRIBUTING.md) for verification steps.

Cite the project using [CITATION.cff](CITATION.cff). Cite Statistics Canada separately when using its data. Before publication, replace the author and repository-owner placeholders with the intended public attribution and repository URL.

## Development note

This project was developed with AI coding assistants under the author's direction; the author reviewed the code, tests and documentation.
