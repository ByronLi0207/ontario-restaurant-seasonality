"""Build the report, one-page summary, figure, and auditable CSV outputs."""

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .analysis import MONTHS, PERIODS, SERIES, analyze
from .data import load_live, load_snapshot


SNAPSHOT_DIRECTORY = Path(__file__).resolve().parents[1] / "data"
REPORT_FILES = (
    Path("pdf/ontario-restaurant-seasonality.pdf"),
    Path("pdf/summary.pdf"),
    Path("seasonal-profile.png"),
    Path("monthly-sales.csv"),
    Path("seasonal-profile.csv"),
    Path("provenance.json"),
)


def _write_monthly(path, results, quality):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("reference_month", "series", "receipts_cad_thousands",
                         "quality", "monthly_index", "daily_index"))
        for year, month in PERIODS:
            for series in SERIES:
                result = results[series]
                period = (year, month)
                writer.writerow((
                    f"{year}-{month:02d}", series, result.sales[period], quality[series, period],
                    f"{result.monthly_index[period]:.6f}", f"{result.daily_index[period]:.6f}",
                ))


def _write_profile(path, results):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("month", "series", "monthly_median", "monthly_min", "monthly_max",
                         "daily_median", "daily_min", "daily_max"))
        for month in MONTHS:
            for series in SERIES:
                monthly = results[series].monthly_profile[month]
                daily = results[series].daily_profile[month]
                scores = (
                    monthly.median, monthly.minimum, monthly.maximum,
                    daily.median, daily.minimum, daily.maximum,
                )
                writer.writerow((f"{month:02d}", series, *(f"{score:.6f}" for score in scores)))


def _build(output_dir, snapshot):
    dataset = load_snapshot(SNAPSHOT_DIRECTORY) if snapshot else load_live()
    results = analyze(dataset.sales)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Render before replacing the published files, so a build error preserves existing output.
    with TemporaryDirectory(prefix=".build-", dir=output_dir) as scratch:
        staging = Path(scratch)
        (staging / "pdf").mkdir()
        os.environ.setdefault("MPLCONFIGDIR", str((staging / ".matplotlib").resolve()))
        from .report import write_reports

        write_reports(results, dataset.provenance, staging / "pdf", staging / "seasonal-profile.png")
        _write_monthly(staging / "monthly-sales.csv", results, dataset.quality)
        _write_profile(staging / "seasonal-profile.csv", results)
        (staging / "provenance.json").write_text(
            json.dumps(dataset.provenance, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        (output_dir / "pdf").mkdir(exist_ok=True)
        for relative_path in REPORT_FILES:
            (staging / relative_path).replace(output_dir / relative_path)

    print(f"Processed {dataset.provenance['observations']} observations ({dataset.provenance['source']}).")
    for relative_path in REPORT_FILES:
        print(f"  {output_dir / relative_path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot", action="store_true",
        help="Use the included release snapshot instead of requesting the live table.",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("output"),
        help="Write files under this directory (default: output).",
    )
    args = parser.parse_args(argv)
    try:
        _build(args.output_dir, args.snapshot)
    except (OSError, ValueError) as error:
        print(f"Report build failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
