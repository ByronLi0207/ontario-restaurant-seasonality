"""Fetch and validate the public Statistics Canada input."""

import csv
import io
import json
import re
import zlib
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
from http.client import IncompleteRead
from pathlib import Path
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from .analysis import MONTHS, PERIODS, SERIES, YEARS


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
DEFAULT_REGION = "Ontario"
# Unadjusted receipts vectors for full-service and limited-service restaurants.
REGIONS = {
    "Canada": ("v42170563", "v42170565"),
    "Newfoundland and Labrador": ("v42170573", "v42170575"),
    "Prince Edward Island": ("v42170583", "v42170585"),
    "Nova Scotia": ("v42170593", "v42170595"),
    "New Brunswick": ("v42170603", "v42170605"),
    "Quebec": ("v42170613", "v42170615"),
    "Ontario": ("v42170623", "v42170625"),
    "Manitoba": ("v42170633", "v42170635"),
    "Saskatchewan": ("v42170643", "v42170645"),
    "Alberta": ("v42170653", "v42170655"),
    "British Columbia": ("v42170663", "v42170665"),
}
DATES = {f"{year}-{month:02d}": (year, month) for year, month in PERIODS}
LEGACY_COLUMNS = ("reference_month", "series", "receipts_cad_thousands", "quality")
COLUMNS = (*LEGACY_COLUMNS, "publication_symbol")
MAX_ARCHIVE_BYTES = 20_000_000
MAX_CSV_BYTES = 30_000_000


@dataclass(frozen=True)
class Dataset:
    sales: dict[str, dict[tuple[int, int], int]]
    quality: dict[tuple[str, tuple[int, int]], str]
    publication_symbols: dict[tuple[str, tuple[int, int]], Optional[str]]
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
            expected_size = getattr(response, "length", None)
            content = response.read(MAX_ARCHIVE_BYTES + 1)
    except HTTPError as error:
        raise ValueError(
            f"Statistics Canada download returned HTTP {error.code}. "
            "Retry later or use --snapshot."
        ) from error
    except IncompleteRead as error:
        raise ValueError("Statistics Canada download was incomplete. Retry or use --snapshot.") from error
    except (URLError, OSError) as error:
        raise ValueError(
            "Statistics Canada download failed. Check the connection or use --snapshot."
        ) from error
    if len(content) > MAX_ARCHIVE_BYTES:
        raise ValueError("Statistics Canada download exceeds the archive size limit")
    if expected_size is not None and len(content) < expected_size:
        raise ValueError("Statistics Canada download was incomplete. Retry or use --snapshot.")
    return content


def _record(observations, reference_month, series, raw_value, quality, publication_symbol=None, *,
            allow_suppressed=False):
    if reference_month not in DATES or series not in SERIES:
        raise ValueError(f"Unexpected observation: {reference_month} {series}")
    if (series, reference_month) in observations:
        raise ValueError(f"Duplicate observation: {reference_month} {series}")
    if allow_suppressed and (raw_value, quality, publication_symbol) == ("", "F", ""):
        observations[series, reference_month] = None
        return
    if not re.fullmatch(r"[1-9][0-9]*", raw_value or ""):
        raise ValueError(f"{reference_month} {series}: sales must be a positive integer")
    if quality not in {"A", "B", "C", "D", "E"}:
        raise ValueError(f"{reference_month} {series}: unsupported quality status {quality!r}")
    if publication_symbol not in {"", "p", "r", None}:
        raise ValueError(f"{reference_month} {series}: unsupported publication symbol")
    observations[series, reference_month] = (int(raw_value), quality, publication_symbol)


def _build_dataset(observations, source, retrieved_on, source_zip_sha256, *, columns=COLUMNS):
    sales = {series: {} for series in SERIES}
    quality = {}
    publication_symbols = {}
    normalized = io.StringIO(newline="")
    writer = csv.writer(normalized, lineterminator="\n")
    writer.writerow(columns)
    for reference_month, period in DATES.items():
        for series in SERIES:
            if (series, reference_month) not in observations:
                raise ValueError(f"Input is missing {reference_month} for {series}")
            value, status, symbol = observations[series, reference_month]
            sales[series][period] = value
            quality[series, period] = status
            publication_symbols[series, period] = symbol
            record = (reference_month, series, value, status)
            if columns == COLUMNS:
                record += (symbol,)
            writer.writerow(record)

    normalized_csv = normalized.getvalue().encode("utf-8")
    return Dataset(
        sales=sales,
        quality=quality,
        publication_symbols=publication_symbols,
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
            "publication_symbol_counts": (
                dict(Counter(symbol for symbol in publication_symbols.values() if symbol))
                if columns == COLUMNS else None
            ),
        },
    )


def _read_header(reader, label):
    header = tuple(next(reader, ()))
    if len(set(header)) != len(header):
        raise ValueError(f"{label} has duplicate column names")
    return header


def _read_rows(reader, header, label):
    for row in reader:
        if len(row) != len(header):
            raise ValueError(
                f"{label} line {reader.line_num}: expected {len(header)} columns, got {len(row)}"
            )
        yield dict(zip(header, row))


def _read_source(stream, region, selected_series):
    label = "Statistics Canada CSV"
    reader = csv.reader(stream, strict=True)
    header = _read_header(reader, label)
    if not SOURCE_COLUMNS <= set(header):
        raise ValueError("Statistics Canada CSV is missing required columns")
    vectors = dict(zip(SERIES, REGIONS[region]))
    observations = {}
    for row in _read_rows(reader, header, label):
        series = SERIES_LABELS.get(row["North American Industry Classification System (NAICS)"])
        reference_month = row["REF_DATE"]
        if (
            series is None
            or (selected_series is not None and series != selected_series)
            or reference_month not in DATES
            or row["GEO"] != region
            or row["Service detail"] != "Receipts"
            or row["Seasonal adjustment"] != "Unadjusted"
        ):
            continue
        if (row["UOM"], row["SCALAR_FACTOR"], row["DECIMALS"]) != ("Dollars", "thousands", "0"):
            raise ValueError(f"{reference_month} {series}: unexpected sales units")
        if row["VECTOR"] != vectors[series]:
            raise ValueError(f"{reference_month} {series}: unexpected Statistics Canada vector")
        if row["TERMINATED"] != "":
            raise ValueError(f"{reference_month} {series}: unsupported publication status")
        _record(observations, reference_month, series, row["VALUE"], row["STATUS"], row["SYMBOL"],
                allow_suppressed=selected_series is not None)
    return observations


def _read_archive(payload, region, series=None):
    try:
        with ZipFile(io.BytesIO(payload)) as archive:
            matches = [entry for entry in archive.infolist() if entry.filename == "21100019.csv"]
            if len(matches) != 1 or matches[0].file_size > MAX_CSV_BYTES:
                raise ValueError("Statistics Canada CSV is missing, ambiguous or too large")
            with archive.open(matches[0]) as member:
                with io.TextIOWrapper(member, encoding="utf-8-sig", newline="") as stream:
                    return _read_source(stream, region, series)
    except (BadZipFile, EOFError, csv.Error, UnicodeDecodeError, NotImplementedError, zlib.error) as error:
        raise ValueError(
            "Could not read the Statistics Canada CSV archive. Retry or use --snapshot."
        ) from error


def dataset_from_archive(payload: bytes, retrieved_on: date) -> Dataset:
    observations = _read_archive(payload, DEFAULT_REGION)
    return _build_dataset(observations, "live download", retrieved_on, sha256(payload).hexdigest())


def load_live_with_archive() -> tuple[Dataset, bytes]:
    """Download once and return the parsed dataset and exact source bytes."""
    archive = download_archive()
    dataset = dataset_from_archive(archive, datetime.now(timezone.utc).date())
    return dataset, archive


def load_live() -> Dataset:
    dataset, _ = load_live_with_archive()
    return dataset


def _read_snapshot_metadata(directory):
    try:
        metadata = json.loads((directory / "snapshot.json").read_text(encoding="utf-8"))
        metadata_date = date.fromisoformat(metadata["retrieved_on"])
        source_hash = metadata["source_zip_sha256"]
        checksum = metadata["snapshot_sha256"]
        if not all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                   for value in (source_hash, checksum)):
            raise ValueError("invalid digest")
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError("Could not read release snapshot or its provenance") from error
    return metadata, metadata_date


def load_regional_sales(directory, region, series):
    """Read one region and format from the verified release archive."""
    metadata, retrieved_on = _read_snapshot_metadata(directory)
    path = directory / "archive" / f"21100019-eng-{retrieved_on}.zip"
    with path.open("rb") as stream:
        payload = stream.read(MAX_ARCHIVE_BYTES + 1)
    if len(payload) > MAX_ARCHIVE_BYTES:
        raise ValueError("Release source archive exceeds the archive size limit")
    if sha256(payload).hexdigest() != metadata["source_zip_sha256"]:
        raise ValueError("Release source archive checksum does not match its provenance")

    observations = _read_archive(payload, region, series)
    for reference_month in DATES:
        if (series, reference_month) not in observations:
            raise ValueError(f"{region}: input is missing {reference_month} for {series}")
    # A suppressed month makes the annual total unknown, so omit the entire year.
    years = tuple(year for year in YEARS if all(
        observations[series, f"{year}-{month:02d}"] is not None for month in MONTHS
    ))
    if not years:
        raise ValueError(f"{region}: no complete years of sales for {series}")
    sales = {
        (year, month): observations[series, f"{year}-{month:02d}"][0]
        for year in years for month in MONTHS
    }
    return sales, years, retrieved_on.isoformat()


def load_snapshot(directory: Path) -> Dataset:
    metadata, metadata_date = _read_snapshot_metadata(directory)
    try:
        content = (directory / SNAPSHOT_NAME).read_bytes()
    except OSError as error:
        raise ValueError("Could not read release snapshot or its provenance") from error

    if sha256(content).hexdigest() != metadata["snapshot_sha256"]:
        raise ValueError("Release snapshot checksum does not match its provenance")
    try:
        with io.StringIO(content.decode("utf-8"), newline="") as stream:
            observations = {}
            reader = csv.reader(stream, strict=True)
            label = "Release snapshot"
            columns = _read_header(reader, label)
            if columns not in (COLUMNS, LEGACY_COLUMNS):
                raise ValueError("Release snapshot has unexpected columns")
            for row in _read_rows(reader, columns, label):
                _record(observations, *(row[column] for column in columns))
    except (csv.Error, UnicodeDecodeError) as error:
        raise ValueError("Could not read release snapshot CSV") from error
    dataset = _build_dataset(observations, "release snapshot", metadata_date, metadata["source_zip_sha256"],
                             columns=columns)
    expected_metadata = dict(dataset.provenance, source="live download")
    if columns == LEGACY_COLUMNS:
        expected_metadata.pop("publication_symbol_counts")
    if dataset.normalized_csv != content or expected_metadata != metadata:
        raise ValueError("Release snapshot content or provenance is inconsistent")
    return dataset
