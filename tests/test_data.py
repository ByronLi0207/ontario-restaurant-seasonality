import csv
import io
import json
import subprocess
import sys
from datetime import date
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from zipfile import ZipFile

import pytest

from data_report.analysis import PERIODS, SERIES
from data_report import data


def make_row(year, month, series):
    return {
        "REF_DATE": f"{year}-{month:02d}",
        "GEO": "Ontario",
        "North American Industry Classification System (NAICS)": {
            "full_service": "Full-service restaurants [722511]",
            "limited_service": "Limited-service eating places [722512]",
        }[series],
        "Service detail": "Receipts",
        "Seasonal adjustment": "Unadjusted",
        "UOM": "Dollars",
        "SCALAR_FACTOR": "thousands",
        "VECTOR": {"full_service": "v42170623", "limited_service": "v42170625"}[series],
        "DECIMALS": "0",
        "STATUS": "B",
        "SYMBOL": "",
        "TERMINATED": "",
        "VALUE": str(1000 + month),
    }


@pytest.fixture
def rows():
    return [make_row(y, m, series) for y, m in PERIODS for series in SERIES]


def make_archive(rows, entry="21100019.csv"):
    content = io.StringIO(newline="")
    writer = csv.DictWriter(content, fieldnames=rows[0])
    writer.writeheader()
    writer.writerows(rows)
    payload = io.BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr(entry, content.getvalue().encode("utf-8-sig"))
    return payload.getvalue()


def test_download_uses_documented_endpoint_and_identifies_client(monkeypatch):
    def open_archive(request, timeout):
        assert request.full_url == data.SOURCE_URL
        assert "data-report" in request.get_header("User-agent")
        assert timeout > 0
        return io.BytesIO(b"example zip")

    monkeypatch.setattr(data, "urlopen", open_archive)
    assert data.download_archive() == b"example zip"


def test_download_error_recommends_release_snapshot(monkeypatch):
    def fail(request, timeout):
        raise HTTPError(request.full_url, 503, "Unavailable", {}, None)

    monkeypatch.setattr(data, "urlopen", fail)
    with pytest.raises(ValueError, match="HTTP 503.*--snapshot"):
        data.download_archive()


def test_reads_only_target_unadjusted_receipts(rows):
    first = rows[0]
    rows += [
        dict(first, GEO="Quebec", VALUE="9"),
        dict(first, **{"Seasonal adjustment": "Seasonally adjusted", "VALUE": "9"}),
        dict(first, **{"Service detail": "Locations", "VALUE": "9"}),
        dict(first, REF_DATE="2026-01", VALUE="9"),
        dict(first, **{"North American Industry Classification System (NAICS)": "Other"}),
    ]
    dataset = data.dataset_from_archive(make_archive(rows), date(2026, 12, 1))
    assert dataset.sales["full_service"][2022, 1] == 1001
    assert dataset.sales["limited_service"][2025, 12] == 1012
    assert dataset.provenance["observations"] == 96
    assert dataset.provenance["quality_counts"] == {"B": 96}
    assert dataset.provenance["retrieved_on"] == "2026-12-01"
    assert dataset.provenance["snapshot_sha256"] == sha256(dataset.normalized_csv).hexdigest()


def test_missing_duplicate_and_corrupt_data_fail(rows):
    with pytest.raises(ValueError, match="missing.*2022-01"):
        data.dataset_from_archive(make_archive(rows[1:]), date(2026, 12, 1))
    with pytest.raises(ValueError, match="Duplicate.*2022-01"):
        data.dataset_from_archive(make_archive(rows + rows[:1]), date(2026, 12, 1))
    with pytest.raises(ValueError, match="Statistics Canada CSV"):
        data.dataset_from_archive(make_archive(rows, "wrong.csv"), date(2026, 12, 1))
    with pytest.raises(ValueError, match="Statistics Canada CSV"):
        data.dataset_from_archive(b"not a zip", date(2026, 12, 1))


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("VALUE", "", "positive integer"),
        ("VALUE", "1.5", "positive integer"),
        ("VALUE", "0", "positive integer"),
        ("SCALAR_FACTOR", "units", "units"),
        ("UOM", "Units", "units"),
        ("VECTOR", "v1", "vector"),
        ("STATUS", "F", "quality"),
        ("SYMBOL", "x", "publication"),
    ],
)
def test_rejects_unusable_target_observations(rows, field, value, message):
    rows[0][field] = value
    with pytest.raises(ValueError, match=message):
        data.dataset_from_archive(make_archive(rows), date(2026, 12, 1))


def test_snapshot_verification_and_roundtrip(rows, tmp_path):
    live = data.dataset_from_archive(make_archive(rows), date(2026, 12, 1))
    snapshot_path = tmp_path / data.SNAPSHOT_NAME
    snapshot_path.write_bytes(live.normalized_csv)
    (tmp_path / "snapshot.json").write_text(json.dumps(live.provenance), encoding="utf-8")
    frozen = data.load_snapshot(tmp_path)
    assert frozen.provenance["source"] == "release snapshot"
    assert frozen.provenance["source_zip_sha256"] == live.provenance["source_zip_sha256"]
    assert frozen.sales == live.sales

    snapshot_path.write_bytes(live.normalized_csv.replace(b"1001", b"1002", 1))
    with pytest.raises(ValueError, match="checksum"):
        data.load_snapshot(tmp_path)


def test_default_command_processes_downloaded_zip(rows, tmp_path):
    archive = make_archive(rows)
    source = tmp_path / "source.zip"
    source.write_bytes(archive)
    output = tmp_path / "report"
    fixture_command = (
        "import runpy\n"
        "import sys\n"
        "from pathlib import Path\n"
        "from data_report import data\n"
        "payload = Path(sys.argv.pop(1)).read_bytes()\n"
        "data.download_archive = lambda: payload\n"
        "runpy.run_module('data_report', run_name='__main__')\n"
    )
    process = subprocess.run(
        [sys.executable, "-c", fixture_command, str(source), "--output-dir", str(output)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert process.returncode == 0, process.stderr
    assert "Processed 96 observations (live download)." in process.stdout

    pointer = json.loads((output / "latest.json").read_text(encoding="utf-8"))
    generation = output / pointer["generation"]
    provenance = json.loads((generation / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["source"] == "live download"
    assert provenance["source_zip_sha256"] == sha256(archive).hexdigest()
    assert provenance["quality_counts"] == {"B": 96}
    with (generation / "monthly-sales.csv").open(newline="", encoding="utf-8") as stream:
        monthly = list(csv.DictReader(stream))
    assert len(monthly) == 96
    assert monthly[0]["receipts_cad_thousands"] == "1001"
    assert (generation / "pdf/ontario-restaurant-seasonality.pdf").stat().st_size > 0
