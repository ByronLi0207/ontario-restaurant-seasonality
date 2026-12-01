# Contributing

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and use Python 3.9 through 3.13. From the repository root, run the checks used by Linux CI:

```sh
uv sync --locked
uv run --locked pytest -q
uv run --locked python -m data_report --snapshot --output-dir output/ci
uv run --locked python scripts/check_public_text.py output/ci
```

Use the bundled data slice for routine tests. To exercise a fresh download from Statistics Canada, run `uv run --locked python -m data_report --output-dir output/live`. Report download failures with the source URL, error, and Python version.

When changing the analysis, include a small input with known expected results and explain how the change affects interpretation. Regenerate the checked-in PDFs, preview, profile CSV, and provenance JSON as needed from the directory named in `output/ci/latest.json`. Check both PDFs for clipped labels or overlapping text and review the preview image. Preserve source attribution on distributed data and derived reports.

Project text and commit messages are in English. Keep local paths, personal information, and downloaded caches out of commits. Use the placeholders in the release template until the repository owner supplies public author and account details.
