"""Split an annual sales target into 12 months using Canadian restaurant sales."""

import argparse
import csv
import json
import os
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from .analysis import (
    MONTHS, PERIODS, SERIES, YEARS, analyze, leave_one_year_out, month_extrema, sales_shares_for_year,
)
from .budget import (
    DEFAULT_ANNUAL_BUDGET_CAD, allocate_annual_budget, annual_budget_shares, load_budget_benchmark,
    parse_annual_budget_cad,
)
from .chart_data import render_chart_html
from .data import DEFAULT_REGION, REGIONS, load_live, load_live_with_archive, load_snapshot
from .publication import stage_generation


SNAPSHOT_DIRECTORY = Path(__file__).resolve().parents[1] / "data"
SOURCE_ARCHIVE_FILE = Path("source-archive.zip")
ANNUAL_BUDGET_FILE = Path("annual-budget.csv")
FORMAT_NAMES = {
    "full_service": "full-service restaurants",
    "limited_service": "limited-service eating places",
}
_RENDER_LOCK = Lock()
REPORT_FILES = (
    Path("pdf/ontario-restaurant-seasonality.pdf"),
    Path("pdf/summary.pdf"),
    Path("pdf/chart-data.html"),
    Path("seasonal-profile.png"),
    Path("normalized-sales.csv"),
    Path("monthly-sales.csv"),
    Path("seasonal-profile.csv"),
    Path("seasonal-ranks.csv"),
    ANNUAL_BUDGET_FILE,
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


def _write_annual_budget(path, results, shares_by_series, annual_budget_cad, *, source_year=None):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        basis_column = "monthly_median_index" if source_year is None else "source_year"
        writer.writerow(("month", "series", basis_column, "annual_budget_share",
                         "annual_budget_cad", "allocated_cad"))
        for series, result in results.items():
            shares = shares_by_series[series]
            allocation = allocate_annual_budget(shares, annual_budget_cad)
            for month in MONTHS:
                basis = source_year
                if basis is None:
                    basis = _index_text(result.monthly_profile[month].median)
                writer.writerow((f"{month:02d}", series, basis, _share_text(shares[month]),
                                 annual_budget_cad, allocation[month]))


def _build_budget(output_dir, series, annual_budget_cad, *, region=DEFAULT_REGION, details=False, prior_year=False):
    result, years, retrieved_on = load_budget_benchmark(SNAPSHOT_DIRECTORY, series, region)
    budget_name = f"annual-budget-{series}"
    if region != DEFAULT_REGION:
        budget_name += f"-{'-'.join(region.lower().split())}"
    if prior_year:
        source_year = years[-1]
        shares = sales_shares_for_year(result, source_year)
        budget_name += "-prior-year"
    else:
        source_year = None
        shares = annual_budget_shares(result.monthly_profile)
    output_dir.mkdir(parents=True, exist_ok=True)
    budget_path = output_dir / f"{budget_name}.csv"
    overwritten = False
    with TemporaryDirectory(prefix=".budget-", dir=output_dir) as scratch:
        pending = Path(scratch) / budget_path.name
        _write_annual_budget(pending, {series: result}, {series: shares}, annual_budget_cad,
                             source_year=source_year)
        try:
            # Publish a complete file only if the destination is still unused.
            os.link(pending, budget_path)
        except OSError as error:
            # Some filesystems can replace a file atomically but cannot create hard links.
            overwritten = isinstance(error, FileExistsError) or os.path.lexists(budget_path)
            os.replace(pending, budget_path)
    if overwritten:
        print(f"Overwrote {budget_path}. Use --output-dir to keep separate budgets.",
              file=sys.stderr)
    print(f"Split CAD {annual_budget_cad:,} across 12 months for {FORMAT_NAMES[series]}.")
    if source_year is not None:
        print(f"Used {source_year} {region} sales shares.")
    elif region != DEFAULT_REGION:
        print(f"Used {region} sales shares.")
    print(f"Open {budget_path}.")
    if details or (source_year is None and years != YEARS):
        if source_year is not None:
            year_label = str(source_year)
        elif len(years) > 1 and years[-1] - years[0] + 1 == len(years):
            year_label = f"{years[0]} to {years[-1]}"
        else:
            year_label = ", ".join(map(str, years))
        print(f"Statistics Canada data for {year_label}, retrieved {retrieved_on}.")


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
    # Matplotlib configuration and rendering state are process-wide.
    with _RENDER_LOCK:
        use_default_cache = "MPLCONFIGDIR" not in os.environ
        use_bundled_fonts = use_default_cache and "MPL_IGNORE_SYSTEM_FONTS" not in os.environ
        if use_default_cache:
            if os.environ.get("MPL_IGNORE_SYSTEM_FONTS") == "":
                # A system font scan needs its own cache to avoid reusing the bundled font list.
                cache = cache / "system-fonts"
            os.environ["MPLCONFIGDIR"] = str(cache.resolve())
        if use_bundled_fonts:
            # Matplotlib 3.11+ can skip system font discovery for these charts.
            os.environ["MPL_IGNORE_SYSTEM_FONTS"] = "1"
        try:
            from .report import write_reports

            (bundle / "pdf").mkdir(parents=True)
            write_reports(results, provenance, bundle / "pdf", bundle / "seasonal-profile.png")
        finally:
            if use_bundled_fonts:
                del os.environ["MPL_IGNORE_SYSTEM_FONTS"]
            if use_default_cache:
                del os.environ["MPLCONFIGDIR"]


def _build(
    output_dir, snapshot, annual_budget_cad=DEFAULT_ANNUAL_BUDGET_CAD, *,
    save_source_zip=False, details=False,
):
    archive = None
    if snapshot:
        dataset = load_snapshot(SNAPSHOT_DIRECTORY)
    elif save_source_zip:
        dataset, archive = load_live_with_archive()
        if sha256(archive).hexdigest() != dataset.provenance["source_zip_sha256"]:
            raise ValueError("Source archive checksum does not match its provenance")
    else:
        dataset = load_live()
    expected_files = REPORT_FILES if archive is None else (*REPORT_FILES, SOURCE_ARCHIVE_FILE)
    results = analyze(dataset.sales)
    shares = {series: annual_budget_shares(result.monthly_profile)
              for series, result in results.items()}
    with stage_generation(output_dir, expected_files) as (bundle, generation):
        _render(bundle, output_dir / ".matplotlib", results, dataset.provenance)
        (bundle / "normalized-sales.csv").write_bytes(dataset.normalized_csv)
        _write_monthly(bundle / "monthly-sales.csv", results, dataset)
        _write_profile(bundle / "seasonal-profile.csv", results, shares)
        _write_ranks(bundle / "seasonal-ranks.csv", results)
        _write_annual_budget(bundle / ANNUAL_BUDGET_FILE, results, shares, annual_budget_cad)
        (bundle / "provenance.json").write_text(
            json.dumps(dataset.provenance, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        (bundle / "pdf/chart-data.html").write_bytes(render_chart_html(bundle).encode("utf-8"))
        if archive is not None:
            (bundle / SOURCE_ARCHIVE_FILE).write_bytes(archive)
    print(f"Built the Ontario sales report for {YEARS[0]} to {YEARS[-1]}.")
    print(f"Open {output_dir / 'latest.json'} to find the report files.")
    if details:
        provenance = dataset.provenance
        print(f"Processed {provenance['observations']} observations ({provenance['source']}).")
        for relative_path in expected_files:
            print(f"  {generation / relative_path}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m data_report", description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--series", choices=SERIES,
        help="Restaurant format for the budget CSV. Uses the included data.",
    )
    mode.add_argument(
        "--report", action="store_true",
        help="Build the full report for both formats. Downloads data unless you use --snapshot.",
    )
    parser.add_argument(
        "--snapshot", action="store_true",
        help="Use the included data. This is the default for the budget CSV.",
    )
    parser.add_argument(
        "--save-source-zip", action="store_true",
        help="Save the downloaded Statistics Canada archive. Requires --report without --snapshot.",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("output"),
        help="Save the budget CSV or report files here (default: output).",
    )
    parser.add_argument(
        "--annual-budget-cad", type=parse_annual_budget_cad, default=DEFAULT_ANNUAL_BUDGET_CAD,
        help="Annual sales target in whole CAD dollars per format (default: %(default)s).",
    )
    parser.add_argument(
        "--region", action="append", choices=REGIONS,
        help="Sales benchmark for --series (default: Ontario).",
    )
    parser.add_argument(
        "--prior-year", action="store_true",
        help="Use the latest complete year's sales shares in the included data. Requires --series.",
    )
    parser.add_argument(
        "--details", action="store_true",
        help="Show data source details and the individual report paths.",
    )
    args = parser.parse_args(argv)
    if args.annual_budget_cad < 0:
        parser.error("--annual-budget-cad must be nonnegative")
    if args.prior_year and args.report:
        parser.error("--prior-year requires --series. Remove --prior-year to build the report.")
    if args.region is not None and args.report:
        parser.error("--region requires --series.")
    if args.region and len(set(args.region)) > 1:
        choices = ", ".join(repr(region) for region in dict.fromkeys(args.region))
        parser.error(f"Conflicting values for --region: {choices}. Keep one value for --region.")
    if args.save_source_zip and not args.report:
        parser.error("--save-source-zip requires --report")
    if args.snapshot and args.save_source_zip:
        parser.error("--save-source-zip requires a live run")
    try:
        if args.report:
            _build(args.output_dir, args.snapshot, args.annual_budget_cad,
                   save_source_zip=args.save_source_zip, details=args.details)
        else:
            _build_budget(args.output_dir, args.series, args.annual_budget_cad,
                          region=args.region[0] if args.region else DEFAULT_REGION, details=args.details,
                          prior_year=args.prior_year)
    except (OSError, ValueError) as error:
        task = "build the report" if args.report else "write the budget CSV"
        print(f"Could not {task}. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
