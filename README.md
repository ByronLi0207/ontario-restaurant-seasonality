# Ontario Restaurant Sales Seasonality

A reproducible analysis of when full-service restaurants and limited-service eating places in Ontario record their strongest and weakest monthly sales.

Owners and managers can use the provincial patterns as a starting point for seasonal staffing, purchasing, and cash-flow planning. The report covers four complete calendar years (2022 through 2025) using unadjusted nominal sales from Statistics Canada.

![Monthly sales seasonality in Ontario by restaurant format](examples/seasonal-profile.png)

February had the lowest typical monthly sales index for both formats (82.8 for full-service and 83.7 for limited-service, where 100 is the same year's average month). The typical peak was December for full-service (113.9) and August for limited-service (108.3). January ranked lowest for both when comparing sales per calendar day. Use monthly totals for cash-flow planning and the per-day comparison to see how month length affects the pattern.

- [Full report (PDF)](examples/ontario-restaurant-seasonality.pdf)
- [One-page summary (PDF)](examples/summary.pdf)
- [Portfolio description](examples/portfolio.md)

## Installation and quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and use Python 3.9 through 3.13. From the repository root, run:

```sh
uv run --locked python -m data_report
```

This command installs the locked dependencies, downloads the public table, and writes the report, summary, chart, and supporting files to `output/`. The data download requires internet access. No Statistics Canada account, API key, or GPU is required.

| Output | Contents |
| --- | --- |
| `output/pdf/ontario-restaurant-seasonality.pdf` | Full report |
| `output/pdf/summary.pdf` | One-page brief for a general audience |
| `output/seasonal-profile.png` | Monthly comparison chart |
| `output/monthly-sales.csv` | Selected monthly sales estimates |
| `output/seasonal-profile.csv` | Calculated seasonal profiles |
| `output/provenance.json` | Input source and fingerprint |

To regenerate the release example from the bundled data slice, use:

```sh
uv run --locked python -m data_report --snapshot
```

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
