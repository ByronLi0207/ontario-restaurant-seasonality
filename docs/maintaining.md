# Contributing

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) and use Python 3.9 through 3.13. From the repository root, run the checks used by CI:

```sh
uv sync --locked
uv run --locked pytest -q
uv run --locked python -m data_report --snapshot --output-dir output/ci
uv run --locked python scripts/package_report.py output/ci --staging-root output/staged
uv run --locked python scripts/check_release.py output/staged
uv run --locked python scripts/check_public_text.py output/ci/latest.json output/ci/runs output/staged
```

GitHub Actions runs the snapshot workflow on Ubuntu with Python 3.9 through 3.13 and on Windows with Python 3.12. The Ubuntu Python 3.12 job uses LibreOffice Calc to exercise the worksheet with edited inputs and verify the staged workbook. That job also checks visible chart text with Tesseract. The Windows job verifies that the snapshot keeps its LF bytes with Git CRLF conversion enabled. Manual workflow runs also test live download on Ubuntu.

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

1. Run `uv run --locked python -m data_report --save-source-zip --output-dir output/live`. Read `output/live/latest.json` and open the generation it names.
2. Copy that generation's `normalized-sales.csv` to `data/ontario_restaurant_sales_2022_2025.csv` and its `provenance.json` to `data/snapshot.json`. Copy `source-archive.zip` from that same generation to `data/archive/21100019-eng-YYYY-MM-DD.zip`, using the provenance retrieval date. Preserve the files' bytes and run the extraction check above to verify both digests and the normalized data.
3. Run `uv run --locked python -m data_report --snapshot --output-dir output/release`, followed by `uv run --locked python scripts/package_report.py output/release --staging-root output/review`. The command prints the complete review generation and points `output/review/latest.json` to it. Review the figures, tables, both PDFs, browser report, and ZIP in that generation. Run `uv run --locked python scripts/check_release.py output/review` to identify changes against the current examples.
4. With LibreOffice Calc installed, run `uv run --locked python scripts/build_budget_workbook.py --rebuild --source-dir output/review --workbook output/review-workbook.xlsx`. The build uses the versioned [worksheet source](scripts/annual-budget.fods) and the staged profile. Repeat the command with `--verify-calculations` in place of `--rebuild` to verify the profile, cached formula results, and allocations. To select a LibreOffice executable for the rebuild, pass its path or command using `--libreoffice`.
5. Use the command below to copy the reviewed report files to `examples/`, then copy the verified workbook to `examples/annual-budget.xlsx`. To keep an existing workbook layout and update its benchmark, run `uv run --locked python scripts/build_budget_workbook.py --refresh` after copying the report files. If it updates the inputs, open and save the workbook in a spreadsheet application to recalculate it, then run the audit.
6. Run `uv run --locked python scripts/readme_headlines.py output/review`, then repeat with `--preview` and `--worked-budget`. Replace the three marked README blocks with the corresponding Markdown. The snapshot test checks them against a fresh build. Update the data notes, archive links, and synthetic workbook preview for the new vintage. Recheck the vintage-specific tests.
7. Run the tests and public scans, then rerun the release comparison against the promoted files.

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

Before publishing updated examples, review both PDFs and the previews for readability and clipped labels. Check displayed names, attribution, and author metadata separately. Run `uv run --locked python scripts/check_public_text.py --ocr output/release/latest.json output/release/runs output/review` with the Tesseract language models listed in [CI](../.github/workflows/ci.yml). This checks current PNGs and raster images embedded in PDFs for CJK characters. The regular scan checks extractable text, metadata, and common disclosure patterns across the public files and reachable history. The report command keeps a local font cache at the output root.

Project text and commit messages are in English. Keep local paths, personal information, and downloaded caches out of commits. Use the placeholders in the release template until the repository owner supplies public author and account details.
