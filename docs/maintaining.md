# Contributing

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) and use Python 3.9 through 3.13. From the repository root, install the locked dependencies and run the tests and budget commands.

```sh
uv sync --locked
uv run --locked pytest -q
uv run --locked python -m data_report --snapshot --series full_service --annual-budget-cad 960000
uv run --locked python -m data_report.pos_budget examples/pos-monthly-sales.csv --series full_service --annual-budget-cad 960000
```

GitHub Actions tests Ubuntu with Python 3.9 through 3.13 and Windows with Python 3.12. The Ubuntu Python 3.12 run uses LibreOffice Calc to exercise the worksheet with edited inputs. The Windows run checks that the snapshot keeps its LF bytes with Git CRLF conversion enabled. A single Ubuntu Python 3.12 run checks the release on pushes and manual runs. Manual runs also check live download.

## Stage a release

Build and check the report locally with these commands.

```sh
uv run --locked python -m data_report --report --snapshot --output-dir output/ci
uv run --locked python scripts/package_report.py output/ci --staging-root output/staged
uv run --locked python scripts/check_release.py output/staged
```

Open `report-bundle.zip` in the directory printed by the package command. Attach that ZIP to the GitHub release for offline use.

## Verify the release extraction

Snapshot mode checks the bundled CSV against its recorded digest. The dated
ZIP under `data/archive/` contains the original English archive from the
retrieval date in `data/snapshot.json`. The following check uses those exact
bytes to verify the SHA-256 and repeat the extraction without a network call.

```sh
uv run --locked python - <<'PY'
from datetime import date
from hashlib import sha256
from pathlib import Path
import json

from data_report.data import SNAPSHOT_NAME, dataset_from_archive

metadata = json.loads(Path("data/snapshot.json").read_text(encoding="utf-8"))
archive = Path("data/archive") / f"21100019-eng-{metadata['retrieved_on']}.zip"
payload = archive.read_bytes()
if sha256(payload).hexdigest() != metadata["source_zip_sha256"]:
    raise SystemExit("The ZIP differs from the recorded release archive.")
result = dataset_from_archive(payload, date.fromisoformat(metadata["retrieved_on"]))
assert result.provenance == metadata
assert result.normalized_csv == Path("data", SNAPSHOT_NAME).read_bytes()
print("Verified the release ZIP and the normalized snapshot.")
PY
```

## Refresh the release data

1. Run `uv run --locked python -m data_report --report --save-source-zip --output-dir output/live`. Read `output/live/latest.json` and open the generation it names.
2. Copy that generation's `normalized-sales.csv` to `data/ontario_restaurant_sales_2022_2025.csv` and its `provenance.json` to `data/snapshot.json`. Copy `source-archive.zip` from that same generation to `data/archive/21100019-eng-YYYY-MM-DD.zip`, using the provenance retrieval date. Preserve the files' bytes and run the extraction check above to verify both digests and the normalized data.
3. Run `uv run --locked python -m data_report --report --snapshot --output-dir output/release`, followed by `uv run --locked python scripts/package_report.py output/release --staging-root output/review`. The package command prints the complete review generation and points `output/review/latest.json` to it. Review the figures, tables, both PDFs, browser report, and ZIP in that generation. Run `uv run --locked python scripts/check_release.py output/review` to identify changes against the current examples.
4. With LibreOffice Calc installed, run `uv run --locked python scripts/build_budget_workbook.py --rebuild --source-dir output/review --workbook output/review-workbook.xlsx`. The build uses the versioned [worksheet source](../scripts/annual-budget.fods) and the staged profile. Repeat the command with `--verify-calculations` in place of `--rebuild` to verify the profile, cached formula results, and allocations. To select a LibreOffice executable for the rebuild, pass its path or command using `--libreoffice`.
5. Use the command below to copy the reviewed report files to `examples/`, then copy the verified workbook to `examples/annual-budget.xlsx`. To keep an existing workbook layout and update its benchmark, run `uv run --locked python scripts/build_budget_workbook.py --refresh` after copying the report files. If it updates the inputs, open and save the workbook in a spreadsheet application to recalculate it, then run the audit.
6. Update the [README](../README.md) data and backtest notes from the staged report. Rerun the commands in the README and [usage guide](usage.md) and update the shown output. Update the archive links for the new vintage and recheck the vintage-specific tests.
7. Run the tests and release text check, then rerun the release comparison against the promoted files.

```sh
uv run --locked python - <<'PY'
from pathlib import Path
from shutil import copyfile

from data_report.publication import generation_from_latest
from scripts.package_report import EXAMPLE_FILE_NAMES

review = generation_from_latest(Path("output/review"))
files = [review / name for name in EXAMPLE_FILE_NAMES]
if any(not file.is_file() or file.stat().st_size == 0 for file in files):
    raise SystemExit("The review directory is incomplete.")
for file in files:
    copyfile(file, Path("examples") / file.name)
PY
```

Use the bundled data slice for routine tests. Report download failures with the source URL, error, and Python version. When changing the analysis, include a small input with known expected results and explain how the change affects interpretation. Preserve source attribution on distributed data and derived reports.

Before publishing updated examples, review both PDFs and the chart for readability and clipped labels. Check displayed names, attribution, and author metadata. Run `uv run --locked python scripts/check_public_text.py --ocr output/release/latest.json output/release/runs output/review` with the Tesseract language models listed in [CI](../.github/workflows/ci.yml). One run checks extractable text, metadata, and common disclosure patterns across public files and reachable history. It also checks text in current PNGs and raster images embedded in PDFs.

Project text and commit messages are in English. Keep local paths, personal information, and downloaded caches out of commits.
