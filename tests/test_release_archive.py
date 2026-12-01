import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from data_report.data import SNAPSHOT_NAME, dataset_from_archive


DATA = Path(__file__).resolve().parents[1] / "data"


def test_dated_source_zip_reproduces_the_bundled_release():
    metadata = json.loads((DATA / "snapshot.json").read_text(encoding="utf-8"))
    retrieved_on = date.fromisoformat(metadata["retrieved_on"])
    archive = DATA / "archive" / f"21100019-eng-{retrieved_on}.zip"
    payload = archive.read_bytes()

    assert sha256(payload).hexdigest() == metadata["source_zip_sha256"]
    result = dataset_from_archive(payload, retrieved_on)
    assert result.provenance == metadata
    assert result.normalized_csv == (DATA / SNAPSHOT_NAME).read_bytes()
