"""Fetch and validate the public Statistics Canada input."""

import csv
import io
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from .analysis import PERIODS, SERIES


TABLE = "21-10-0019-01"
SOURCE_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/21100019-eng.zip"
SNAPSHOT_NAME = "ontario_restaurant_sales_2022_2025.csv"
SOURCE_COLUMNS = {
    "REF_DATE", "GEO", "North American Industry Classification System (NAICS)",
    "Service detail", "Seasonal adjustment", "UOM", "SCALAR_FACTOR", "VECTOR",
    "VALUE", "STATUS", "SYMBOL", "TERMINATED", "DECIMALS",
}
SERIES_LABELS = {
    "Full-service restaurants [722511]": "full_service",
    "Limited-service eating places [722512]": "limited_service",
}
VECTORS = {"full_service": "v42170623", "limited_service": "v42170625"}
DATES = {f"{year}-{month:02d}": (year, month) for year, month in PERIODS}
COLUMNS = ("reference_month", "series", "receipts_cad_thousands", "quality")
MAX_ARCHIVE_BYTES = 20_000_000
MAX_CSV_BYTES = 30_000_000


@dataclass(frozen=True)
class Dataset:
    sales: dict[str, dict[tuple[int, int], int]]
    quality: dict[tuple[str, tuple[int, int]], str]
    normalized_csv: bytes
    provenance: dict


def download_archive() -> bytes:
    """Download the bounded official CSV archive without authentication."""
    request = Request(
        SOURCE_URL,
        headers={"User-Agent": "data-report/0.1 (public Statistics Canada analysis)",
                 "Accept": "application/zip"},
    )
    try:
        with urlopen(request, timeout=30) as response:
            content = response.read(MAX_ARCHIVE_BYTES + 1)
    except HTTPError as error:
        raise ValueError(
            f"Statistics Canada download returned HTTP {error.code}. "
            "Retry later or use --snapshot."
        ) from error
    except (URLError, OSError) as error:
        raise ValueError(
            "Statistics Canada download failed. Check the connection or use --snapshot."
        ) from error
    if len(content) > MAX_ARCHIVE_BYTES:
        raise ValueError("Statistics Canada download exceeds the archive size limit")
    return content


def _record(observations, reference_month, series, raw_value, quality):
    if reference_month not in DATES or series not in SERIES:
        raise ValueError(f"Unexpected observation: {reference_month} {series}")
    if (series, reference_month) in observations:
        raise ValueError(f"Duplicate observation: {reference_month} {series}")
    if not re.fullmatch(r"[1-9][0-9]*", raw_value or ""):
        raise ValueError(f"{reference_month} {series}: sales must be a positive integer")
    if quality not in {"A", "B", "C", "D", "E"}:
        raise ValueError(f"{reference_month} {series}: unsupported quality status {quality!r}")
    observations[series, reference_month] = (int(raw_value), quality)


def _build_dataset(observations, source, retrieved_on, source_zip_sha256):
    sales = {series: {} for series in SERIES}
    quality = {}
    normalized = io.StringIO(newline="")
    writer = csv.writer(normalized, lineterminator="\n")
    writer.writerow(COLUMNS)
    for reference_month, period in DATES.items():
        for series in SERIES:
            if (series, reference_month) not in observations:
                raise ValueError(f"Input is missing {reference_month} for {series}")
            value, status = observations[series, reference_month]
            sales[series][period] = value
            quality[series, period] = status
            writer.writerow((reference_month, series, value, status))

    normalized_csv = normalized.getvalue().encode("utf-8")
    return Dataset(
        sales=sales,
        quality=quality,
        normalized_csv=normalized_csv,
        provenance={
            "source": source,
            "table": TABLE,
            "download_url": SOURCE_URL,
            "retrieved_on": retrieved_on.isoformat(),
            "source_zip_sha256": source_zip_sha256,
            "snapshot_sha256": sha256(normalized_csv).hexdigest(),
            "observations": len(quality),
            "quality_counts": dict(Counter(quality.values())),
        },
    )


def _read_source(stream):
    reader = csv.DictReader(stream)
    if reader.fieldnames is None or not SOURCE_COLUMNS <= set(reader.fieldnames):
        raise ValueError("Statistics Canada CSV is missing required columns")
    observations = {}
    for row in reader:
        series = SERIES_LABELS.get(row["North American Industry Classification System (NAICS)"])
        reference_month = row["REF_DATE"]
        if (
            series is None
            or reference_month not in DATES
            or row["GEO"] != "Ontario"
            or row["Service detail"] != "Receipts"
            or row["Seasonal adjustment"] != "Unadjusted"
        ):
            continue
        if (row["UOM"], row["SCALAR_FACTOR"], row["DECIMALS"]) != ("Dollars", "thousands", "0"):
            raise ValueError(f"{reference_month} {series}: unexpected sales units")
        if row["VECTOR"] != VECTORS[series]:
            raise ValueError(f"{reference_month} {series}: unexpected Statistics Canada vector")
        if row["SYMBOL"] not in {"", "r", "p"} or row["TERMINATED"] != "":
            raise ValueError(f"{reference_month} {series}: unsupported publication status")
        _record(observations, reference_month, series, row["VALUE"], row["STATUS"])
    return observations


def dataset_from_archive(payload: bytes, retrieved_on: date) -> Dataset:
    try:
        with ZipFile(io.BytesIO(payload)) as archive:
            matches = [entry for entry in archive.infolist() if entry.filename == "21100019.csv"]
            if len(matches) != 1 or matches[0].file_size > MAX_CSV_BYTES:
                raise ValueError("Statistics Canada CSV is missing, ambiguous or too large")
            with archive.open(matches[0]) as member:
                with io.TextIOWrapper(member, encoding="utf-8-sig", newline="") as stream:
                    observations = _read_source(stream)
    except (BadZipFile, csv.Error, UnicodeDecodeError, NotImplementedError) as error:
        raise ValueError("Could not read the Statistics Canada CSV archive") from error
    return _build_dataset(observations, "live download", retrieved_on, sha256(payload).hexdigest())


def load_live() -> Dataset:
    archive = download_archive()
    return dataset_from_archive(archive, datetime.now(timezone.utc).date())


def load_snapshot(directory: Path) -> Dataset:
    try:
        metadata = json.loads((directory / "snapshot.json").read_text(encoding="utf-8"))
        metadata_date = date.fromisoformat(metadata["retrieved_on"])
        source_hash = metadata["source_zip_sha256"]
        checksum = metadata["snapshot_sha256"]
        if not all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                   for value in (source_hash, checksum)):
            raise ValueError("invalid digest")
        content = (directory / SNAPSHOT_NAME).read_bytes()
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError("Could not read release snapshot or its provenance") from error

    if sha256(content).hexdigest() != checksum:
        raise ValueError("Release snapshot checksum does not match its provenance")
    with io.StringIO(content.decode("utf-8"), newline="") as stream:
        observations = {}
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError("Release snapshot has unexpected columns")
        for row in reader:
            _record(observations, *(row[column] for column in COLUMNS))
    dataset = _build_dataset(observations, "release snapshot", metadata_date, source_hash)
    expected_metadata = dict(dataset.provenance, source="live download")
    if dataset.normalized_csv != content or expected_metadata != metadata:
        raise ValueError("Release snapshot content or provenance is inconsistent")
    return dataset
