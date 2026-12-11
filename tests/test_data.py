import csv
import io
import json
import os
import subprocess
import sys
from datetime import date
from hashlib import sha256
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from data_report.analysis import PERIODS, SERIES
from data_report import data
from data_report.__main__ import main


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
    return archive_csv(content.getvalue(), entry)


def archive_csv(content, entry="21100019.csv"):
    payload = io.BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr(entry, content.encode("utf-8-sig"))
    return payload.getvalue()


def test_dated_source_zip_reproduces_the_bundled_release():
    directory = Path(__file__).resolve().parents[1] / "data"
    metadata = json.loads((directory / "snapshot.json").read_text(encoding="utf-8"))
    retrieved_on = date.fromisoformat(metadata["retrieved_on"])
    payload = (directory / "archive" / f"21100019-eng-{retrieved_on}.zip").read_bytes()

    assert sha256(payload).hexdigest() == metadata["source_zip_sha256"]
    result = data.dataset_from_archive(payload, retrieved_on)
    assert result.provenance == metadata
    assert result.normalized_csv == (directory / data.SNAPSHOT_NAME).read_bytes()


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


@pytest.mark.parametrize("raises_on_read", [False, True])
def test_incomplete_download_recommends_release_snapshot(monkeypatch, raises_on_read):
    class Response(io.BytesIO):
        length = 100

        def read(self, size):
            if raises_on_read:
                raise IncompleteRead(b"short", self.length - 5)
            return super().read(size)

    monkeypatch.setattr(data, "urlopen", lambda request, timeout: Response(b"short"))
    with pytest.raises(ValueError, match="incomplete.*--snapshot"):
        data.download_archive()


def test_incomplete_download_exits_cleanly(monkeypatch, tmp_path, capsys):
    class Response(io.BytesIO):
        def read(self, size):
            raise IncompleteRead(b"short", 95)

    monkeypatch.setattr(data, "urlopen", lambda request, timeout: Response())
    assert main(["--report", "--output-dir", str(tmp_path)]) == 1
    assert "--snapshot" in capsys.readouterr().err
    assert not (tmp_path / "latest.json").exists()


def test_damaged_deflate_stream_exits_with_snapshot_guidance(monkeypatch, tmp_path, capsys):
    name = "21100019.csv"
    payload = io.BytesIO()
    with ZipFile(payload, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(name, b"REF_DATE,VALUE\n2022-01,100\n")

    damaged = bytearray(payload.getvalue())
    # Set the first block type to reserved 3 while keeping the ZIP directory intact.
    damaged[30 + len(name)] = 0x07
    monkeypatch.setattr(data, "download_archive", lambda: bytes(damaged))

    assert main(["--report", "--output-dir", str(tmp_path)]) == 1
    assert "Retry or use --snapshot" in capsys.readouterr().err
    assert not (tmp_path / "latest.json").exists()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda header, row: (header + ["VALUE"], row + ["999"]), "duplicate column"),
        (lambda header, row: (header, row + ["extra"]), "expected 13 columns"),
        (lambda header, row: (header, row[:-1]), "expected 13 columns"),
    ],
    ids=("duplicate-value", "wide-row", "short-row"),
)
def test_rejects_malformed_source_shape(rows, change, message):
    header, row = change(list(rows[0]), list(rows[0].values()))
    text = io.StringIO(newline="")
    csv.writer(text).writerows([header, row])
    with pytest.raises(ValueError, match=message):
        data.dataset_from_archive(archive_csv(text.getvalue()), date(2026, 12, 1))


def test_publication_symbols_affect_normalized_digest(rows, tmp_path):
    original = data.dataset_from_archive(make_archive(rows), date(2026, 12, 1))
    rows[0]["SYMBOL"] = "p"
    rows[1]["SYMBOL"] = "r"
    flagged = data.dataset_from_archive(make_archive(rows), date(2026, 12, 1))
    assert flagged.sales == original.sales
    assert flagged.quality == original.quality
    assert original.provenance["publication_symbol_counts"] == {}
    assert flagged.provenance["publication_symbol_counts"] == {"p": 1, "r": 1}
    assert flagged.publication_symbols["full_service", (2022, 1)] == "p"
    assert flagged.publication_symbols["limited_service", (2022, 1)] == "r"
    assert flagged.provenance["snapshot_sha256"] != original.provenance["snapshot_sha256"]
    assert flagged.normalized_csv.splitlines()[0].endswith(b",publication_symbol")
    assert flagged.normalized_csv.splitlines()[1].endswith(b",B,p")

    (tmp_path / data.SNAPSHOT_NAME).write_bytes(flagged.normalized_csv)
    (tmp_path / "snapshot.json").write_text(json.dumps(flagged.provenance), encoding="utf-8")
    frozen = data.load_snapshot(tmp_path)
    assert frozen.publication_symbols == flagged.publication_symbols


def test_legacy_snapshot_retains_original_hash_without_inferred_symbols(rows, tmp_path):
    current = data.dataset_from_archive(make_archive(rows), date(2026, 12, 1))
    stripped = []
    for line in current.normalized_csv.splitlines():
        stripped.append(line.rsplit(b",", 1)[0])
    legacy = b"\n".join(stripped) + b"\n"
    provenance = dict(current.provenance, snapshot_sha256=sha256(legacy).hexdigest())
    provenance.pop("publication_symbol_counts")
    (tmp_path / data.SNAPSHOT_NAME).write_bytes(legacy)
    (tmp_path / "snapshot.json").write_text(json.dumps(provenance), encoding="utf-8")
    loaded = data.load_snapshot(tmp_path)
    assert loaded.normalized_csv == legacy
    assert loaded.provenance["snapshot_sha256"] == provenance["snapshot_sha256"]
    assert loaded.provenance["publication_symbol_counts"] is None
    assert set(loaded.publication_symbols.values()) == {None}


@pytest.mark.parametrize(
    ("row_number", "addition", "message"),
    [(0, b",quality", "duplicate column"), (1, b",extra", "expected 5 columns")],
)
def test_bad_snapshot_shape_fails_even_if_digest_matches(rows, tmp_path, row_number, addition, message):
    live = data.dataset_from_archive(make_archive(rows), date(2026, 12, 1))
    lines = live.normalized_csv.splitlines()
    lines[row_number] += addition
    malformed = b"\n".join(lines) + b"\n"
    metadata = dict(live.provenance, snapshot_sha256=sha256(malformed).hexdigest())
    (tmp_path / data.SNAPSHOT_NAME).write_bytes(malformed)
    (tmp_path / "snapshot.json").write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        data.load_snapshot(tmp_path)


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


@pytest.mark.parametrize("save_source_zip", [False, True])
def test_live_command_processes_downloaded_zip(rows, tmp_path, save_source_zip):
    rows[0]["SYMBOL"] = "p"
    rows[1]["SYMBOL"] = "r"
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
        "downloads = []\n"
        "def fake_download():\n"
        "    assert not downloads, 'The archive must only be requested once'\n"
        "    downloads.append(True)\n"
        "    return payload\n"
        "data.download_archive = fake_download\n"
        "runpy.run_module('data_report', run_name='__main__')\n"
    )
    command = [
        sys.executable, "-c", fixture_command, str(source), "--report", "--output-dir", str(output),
    ]
    if save_source_zip:
        command.extend(("--save-source-zip", "--details"))
    process = subprocess.run(
        command,
        cwd=Path(__file__).resolve().parents[1],
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        capture_output=True,
        encoding="utf-8",
        timeout=90,
    )
    assert process.returncode == 0, process.stderr
    assert str(output / "latest.json") in process.stdout

    pointer = json.loads((output / "latest.json").read_text(encoding="utf-8"))
    generation = output / pointer["generation"]
    provenance = json.loads((generation / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["source"] == "live download"
    assert provenance["source_zip_sha256"] == sha256(archive).hexdigest()
    retained = generation / "source-archive.zip"
    if save_source_zip:
        assert retained.read_bytes() == archive
        assert sha256(retained.read_bytes()).hexdigest() == provenance["source_zip_sha256"]
        assert str(retained) in process.stdout
    else:
        assert not retained.exists()
    assert provenance["quality_counts"] == {"B": 96}
    assert provenance["publication_symbol_counts"] == {"p": 1, "r": 1}
    normalized = (generation / "normalized-sales.csv").read_bytes()
    assert sha256(normalized).hexdigest() == provenance["snapshot_sha256"]
    assert normalized == data.dataset_from_archive(archive, date(2026, 12, 1)).normalized_csv
    with (generation / "monthly-sales.csv").open(newline="", encoding="utf-8") as stream:
        monthly = list(csv.DictReader(stream))
    assert len(monthly) == 96
    assert monthly[0]["receipts_cad_thousands"] == "1001"
    assert [row["publication_symbol"] for row in monthly[:3]] == ["p", "r", ""]
    assert (generation / "pdf/ontario-restaurant-seasonality.pdf").stat().st_size > 0


def test_snapshot_rejects_source_zip_option(tmp_path, capsys):
    output = tmp_path / "report"
    with pytest.raises(SystemExit) as error:
        main(["--report", "--snapshot", "--save-source-zip", "--output-dir", str(output)])
    assert error.value.code == 2
    assert "--save-source-zip requires a live run" in capsys.readouterr().err
    assert not output.exists()
