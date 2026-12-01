# Contributing

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and use Python 3.9 through 3.13. From the repository root, run the checks used by CI:

```sh
uv sync --locked
uv run --locked pytest -q
uv run --locked python -m data_report --snapshot --output-dir output/ci
uv run --locked python scripts/check_public_text.py output/ci
```

GitHub Actions runs the snapshot workflow on Ubuntu with Python 3.9, 3.12, and 3.13 and on Windows with Python 3.12. The Windows job verifies that the snapshot keeps its LF bytes with Git CRLF conversion enabled. Manual workflow runs also test live download on Ubuntu.

## Refresh the release data

1. Run `uv run --locked python -m data_report --output-dir output/live`. Read `output/live/latest.json` and open the generation it names.
2. Copy that generation's `normalized-sales.csv` to `data/ontario_restaurant_sales_2022_2025.csv` and its `provenance.json` to `data/snapshot.json` as a pair. Copy the CSV as bytes to preserve the SHA-256. The provenance must be from the same live generation.
3. Run `uv run --locked python -m data_report --snapshot --output-dir output/release`. From the generation named in `output/release/latest.json`, copy the two PDFs, preview PNG, monthly sales CSV, profile CSV, ranks CSV, and provenance JSON to `examples/`, using their filenames without the generation directories.
4. Check the retrieval date, source quality and publication symbols, headline results, and sample figures in the README and data notes. Run the tests and public scan on the release generation.

Use the bundled data slice for routine tests. Report download failures with the source URL, error, and Python version. When changing the analysis, include a small input with known expected results and explain how the change affects interpretation. Preserve source attribution on distributed data and derived reports.

Before publishing updated examples, review both PDFs and the preview for readability, clipped labels, and English raster text. Review displayed attribution and author metadata separately. The automated scan reads extractable PDF text, metadata, and common disclosure patterns.

Project text and commit messages are in English. Keep local paths, personal information, and downloaded caches out of commits. Use the placeholders in the release template until the repository owner supplies public author and account details.
