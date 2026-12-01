# Contributing

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) and use Python 3.9 through 3.13. From the repository root, run the checks used by CI:

```sh
uv sync --locked
uv run --locked pytest -q
uv run --locked python -m data_report --snapshot --output-dir output/ci
uv run --locked python scripts/check_public_text.py output/ci
```

GitHub Actions runs the snapshot workflow on Ubuntu with Python 3.9 through 3.13 and on Windows with Python 3.12. The Windows job verifies that the snapshot keeps its LF bytes with Git CRLF conversion enabled. Manual workflow runs also test live download on Ubuntu.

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
3. Run `uv run --locked python -m data_report --snapshot --output-dir output/release`. From the generation named in `output/release/latest.json`, copy the two PDFs, their HTML chart companion, preview PNG, monthly sales CSV, profile CSV, ranks CSV, annual budget CSV, and provenance JSON to `examples/`, using their filenames without the generation directories. Run `uv run --locked python scripts/chart_data.py output/release` to regenerate the Markdown chart companion.
4. Update the retrieval date, source quality, publication symbols, headline results, omission table, and archive links in the README and data notes. Run the tests and public scan on the release generation. The tests compare the public figures and omission table with the snapshot exports.

Use the bundled data slice for routine tests. Report download failures with the source URL, error, and Python version. When changing the analysis, include a small input with known expected results and explain how the change affects interpretation. Preserve source attribution on distributed data and derived reports.

Before publishing updated examples, review both PDFs and the preview for readability, clipped labels, and English raster text. Review displayed attribution and author metadata separately. The automated scan reads extractable PDF text, metadata, and common disclosure patterns.

Project text and commit messages are in English. Keep local paths, personal information, and downloaded caches out of commits. Use the placeholders in the release template until the repository owner supplies public author and account details.
