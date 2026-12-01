"""Build the report, one-page summary, figure, and auditable CSV outputs."""

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory
from uuid import uuid4

from .analysis import MONTHS, PERIODS, SERIES, YEARS, analyze, leave_one_year_out, month_extrema
from .budget import DEFAULT_ANNUAL_BUDGET_CAD, allocate_annual_budget, annual_budget_shares
from .data import load_live, load_snapshot


SNAPSHOT_DIRECTORY = Path(__file__).resolve().parents[1] / "data"
REPORT_FILES = (
    Path("pdf/ontario-restaurant-seasonality.pdf"),
    Path("pdf/summary.pdf"),
    Path("seasonal-profile.png"),
    Path("normalized-sales.csv"),
    Path("monthly-sales.csv"),
    Path("seasonal-profile.csv"),
    Path("seasonal-ranks.csv"),
    Path("annual-budget.csv"),
    Path("provenance.json"),
)


def _index_text(value):
    return f"{float(round(value, 6)):.6f}"


def _share_text(value):
    return f"{float(round(value, 10)):.10f}"


def _write_monthly(path, results, dataset):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("reference_month", "series", "receipts_cad_thousands",
                         "quality", "monthly_index", "daily_index", "publication_symbol"))
        for year, month in PERIODS:
            for series in SERIES:
                result = results[series]
                period = (year, month)
                symbol = dataset.publication_symbols[series, period]
                writer.writerow((
                    f"{year}-{month:02d}", series, result.sales[period], dataset.quality[series, period],
                    _index_text(result.monthly_index[period]), _index_text(result.daily_index[period]),
                    "unknown" if symbol is None else symbol,
                ))


def _write_profile(path, results, shares_by_series):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("month", "series", "monthly_median", "monthly_min", "monthly_max",
                         "daily_median", "daily_min", "daily_max", "annual_budget_share"))
        for month in MONTHS:
            for series in SERIES:
                monthly = results[series].monthly_profile[month]
                daily = results[series].daily_profile[month]
                scores = (
                    monthly.median, monthly.minimum, monthly.maximum,
                    daily.median, daily.minimum, daily.maximum,
                )
                writer.writerow((f"{month:02d}", series, *map(_index_text, scores),
                                 _share_text(shares_by_series[series][month])))


def _write_annual_budget(path, results, shares_by_series, annual_budget_cad):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("month", "series", "monthly_median_index", "annual_budget_share",
                         "annual_budget_cad", "allocated_cad"))
        for series in SERIES:
            shares = shares_by_series[series]
            allocation = allocate_annual_budget(shares, annual_budget_cad)
            for month in MONTHS:
                writer.writerow((f"{month:02d}", series,
                                 _index_text(results[series].monthly_profile[month].median),
                                 _share_text(shares[month]), annual_budget_cad, allocation[month]))


def _write_ranks(path, results):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("series", "basis", "comparison", "year", "lowest_months", "highest_months"))
        for series in SERIES:
            result = results[series]
            for basis, index in (("monthly", result.monthly_index), ("daily", result.daily_index)):
                annual = {
                    year: month_extrema({month: index[year, month] for month in MONTHS})
                    for year in YEARS
                }
                for comparison, ranks in (("single_year", annual), ("omit_year", leave_one_year_out(index))):
                    for year, extrema in ranks.items():
                        low = "|".join(f"{month:02d}" for month in extrema.low)
                        high = "|".join(f"{month:02d}" for month in extrema.high)
                        writer.writerow((series, basis, comparison, year, low, high))


def _render(bundle, cache, results, provenance):
    use_temporary_cache = "MPLCONFIGDIR" not in os.environ
    if use_temporary_cache:
        os.environ["MPLCONFIGDIR"] = str(cache.resolve())
    try:
        from .report import write_reports

        (bundle / "pdf").mkdir(parents=True)
        write_reports(results, provenance, bundle / "pdf", bundle / "seasonal-profile.png")
    finally:
        if use_temporary_cache:
            del os.environ["MPLCONFIGDIR"]


def _build(output_dir, snapshot, annual_budget_cad=DEFAULT_ANNUAL_BUDGET_CAD):
    dataset = load_snapshot(SNAPSHOT_DIRECTORY) if snapshot else load_live()
    results = analyze(dataset.sales)
    shares = {series: annual_budget_shares(result.monthly_profile)
              for series, result in results.items()}
    runs_dir = output_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    generation = runs_dir / uuid4().hex
    latest = output_dir / "latest.json"

    with TemporaryDirectory(prefix=".build-", dir=output_dir) as scratch:
        staging = Path(scratch)
        bundle = staging / "bundle"
        _render(bundle, staging / ".matplotlib", results, dataset.provenance)
        (bundle / "normalized-sales.csv").write_bytes(dataset.normalized_csv)
        _write_monthly(bundle / "monthly-sales.csv", results, dataset)
        _write_profile(bundle / "seasonal-profile.csv", results, shares)
        _write_ranks(bundle / "seasonal-ranks.csv", results)
        _write_annual_budget(bundle / "annual-budget.csv", results, shares, annual_budget_cad)
        (bundle / "provenance.json").write_text(
            json.dumps(dataset.provenance, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        for relative_path in REPORT_FILES:
            artifact = bundle / relative_path
            if not artifact.is_file() or artifact.stat().st_size == 0:
                raise ValueError(f"Missing or empty report artifact: {relative_path}")

        pending = staging / latest.name
        pointer = {"generation": generation.relative_to(output_dir).as_posix()}
        pending.write_text(json.dumps(pointer) + "\n", encoding="utf-8")

        # Readers resolve a single pointer to a complete set of files. Keep earlier
        # generations because other readers may still be using them.
        bundle.rename(generation)
        try:
            os.replace(pending, latest)
        except OSError:
            rmtree(generation, ignore_errors=True)
            raise

    print(f"Processed {dataset.provenance['observations']} observations ({dataset.provenance['source']}).")
    print(f"  {latest}")
    for relative_path in REPORT_FILES:
        print(f"  {generation / relative_path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot", action="store_true",
        help="Use the included release snapshot instead of requesting the live table.",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("output"),
        help="Write versioned reports and latest.json under this directory (default: output).",
    )
    parser.add_argument(
        "--annual-budget-cad", type=int, default=DEFAULT_ANNUAL_BUDGET_CAD,
        help="Annual sales budget in whole CAD dollars per format (default: %(default)s).",
    )
    args = parser.parse_args(argv)
    if args.annual_budget_cad < 0:
        parser.error("--annual-budget-cad must be nonnegative")
    try:
        _build(args.output_dir, args.snapshot, args.annual_budget_cad)
    except (OSError, ValueError) as error:
        print(f"Report build failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
