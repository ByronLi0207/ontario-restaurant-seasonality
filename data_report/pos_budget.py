"""Split a restaurant sales target using its POS history and the Ontario benchmark."""

import argparse
import csv
import re
import sys
from fractions import Fraction
from pathlib import Path

from .analysis import MONTHS, SERIES, analyze
from .budget import allocate_annual_budget, annual_budget_shares
from .data import load_snapshot


_REFERENCE_MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
_AMOUNT = re.compile(r"\$?([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.([0-9]{1,2}))?")
_UNDECODED_BYTE = re.compile("[\udc80-\udcff]")


def _records(stream):
    reader = csv.reader(stream, strict=True, skipinitialspace=True)
    while True:
        line = reader.line_num + 1
        try:
            row = next(reader)
        except StopIteration:
            return
        except csv.Error as error:
            raise ValueError(
                f"line {line}: invalid CSV record ({error}). "
                "Close quoted fields, double quotes inside them, and place commas directly after closing quotes."
            ) from error
        for column, value in enumerate(row, start=1):
            if _UNDECODED_BYTE.search(value):
                raise ValueError(f"line {line}, column {column}: invalid UTF-8. Re-export as UTF-8 CSV.")
        if any(value.strip() for value in row):
            yield line, row


def _cell(line, column, field):
    return f"line {line}, column {column + 1} ({field!r})"


def _read_monthly_sales(path):
    # Keep invalid bytes until parsing can identify their row and column.
    with path.open(encoding="utf-8-sig", errors="surrogateescape", newline="") as stream:
        records = _records(stream)
        header_line, raw_header = next(records, (1, []))
        header = ["_".join(field.casefold().split()) for field in raw_header]
        columns = {}
        for field in ("month", "net_sales_cad"):
            matches = [column for column, name in enumerate(header) if name == field]
            if not matches:
                raise ValueError(
                    f"line {header_line}, column {field!r}: missing required header. "
                    "Use comma-separated columns named month and net_sales_cad."
                )
            if len(matches) > 1:
                raise ValueError(f"{_cell(header_line, matches[1], field)}: duplicate header")
            columns[field] = matches[0]

        month_column = columns["month"]
        amount_column = columns["net_sales_cad"]
        year = None
        sales = {}
        for line, row in records:
            if len(row) < len(header):
                column = len(row)
                raise ValueError(
                    f"{_cell(line, column, header[column])}: missing field. Match the columns in the header."
                )
            if len(row) > len(header):
                raise ValueError(
                    f"line {line}, column {len(header) + 1}: extra field. "
                    "Match the columns in the header and quote amounts with thousands separators."
                )
            reference = row[month_column].strip()
            month_cell = _cell(line, month_column, "month")
            if not reference:
                raise ValueError(f"{month_cell}: missing month. Enter the month in YYYY-MM format.")
            if not _REFERENCE_MONTH.fullmatch(reference) or reference[:4] == "0000":
                raise ValueError(f"{month_cell}: expected a calendar month in YYYY-MM format")
            row_year, raw_month = reference.split("-")
            month = int(raw_month)
            if year is None:
                year = row_year
            if row_year != year:
                raise ValueError(f"{month_cell}: expected a month in {year}, found {reference}")
            if month in sales:
                raise ValueError(
                    f"{month_cell}: duplicate month {reference}. "
                    "Total transactions by month and keep one row per month."
                )

            amount_cell = _cell(line, amount_column, "net_sales_cad")
            raw_amount = row[amount_column].strip()
            if not raw_amount:
                raise ValueError(f"{amount_cell}: missing amount. Enter net sales before tax, or 0 if closed.")
            amount = _AMOUNT.fullmatch(raw_amount)
            if not amount:
                raise ValueError(f"{amount_cell}: expected a nonnegative CAD amount with up to two decimals")
            dollars, cents = amount.groups()
            try:
                whole_dollars = int(dollars.replace(",", ""))
            except ValueError as error:
                raise ValueError(f"{amount_cell}: amount has too many digits. Check the exported sales.") from error
            sales[month] = whole_dollars * 100 + int((cents or "").ljust(2, "0"))

    month_header = _cell(header_line, month_column, "month")
    if year is None:
        raise ValueError(f"{month_header}: expected 12 monthly rows for one calendar year")
    missing = [f"{year}-{month:02d}" for month in MONTHS if month not in sales]
    if missing:
        raise ValueError(f"{month_header}: missing months {', '.join(missing)}. Add one row per missing month.")
    if not any(sales.values()):
        amount_header = _cell(header_line, amount_column, "net_sales_cad")
        raise ValueError(
            f"{amount_header}: annual net sales must be greater than zero. "
            "Use a year with at least one positive sales month."
        )
    return year, sales


def _percent(share):
    return f"{float(round(100 * share, 4)):.4f}"


def _write_budget(output, year, sales, series, target):
    snapshot = Path(__file__).resolve().parents[1] / "data"
    benchmark = analyze(load_snapshot(snapshot).sales)[series]
    ontario_shares = annual_budget_shares(benchmark.monthly_profile)
    total = sum(sales.values())
    store_shares = {month: Fraction(amount, total) for month, amount in sales.items()}
    store_budget = allocate_annual_budget(store_shares, target)
    ontario_budget = allocate_annual_budget(ontario_shares, target)

    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("source_month", "net_sales_cad", "store_share_pct", "ontario_share_pct",
                     "share_gap_pp", "store_budget_cad", "ontario_budget_cad"))
    for month in MONTHS:
        dollars, cents = divmod(sales[month], 100)
        store = store_shares[month]
        ontario = ontario_shares[month]
        writer.writerow((f"{year}-{month:02d}", f"{dollars}.{cents:02d}", _percent(store),
                         _percent(ontario), _percent(store - ontario),
                         store_budget[month], ontario_budget[month]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sales_csv", type=Path, help="CSV with month and net_sales_cad columns.")
    parser.add_argument("--series", choices=SERIES, required=True, help="Ontario restaurant format.")
    parser.add_argument("--annual-budget-cad", type=int, required=True, help="Target in whole CAD dollars.")
    args = parser.parse_args(argv)
    if args.annual_budget_cad < 0:
        parser.error("--annual-budget-cad must be nonnegative")
    try:
        year, sales = _read_monthly_sales(args.sales_csv)
        _write_budget(sys.stdout, year, sales, args.series, args.annual_budget_cad)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    zero_sales = [f"{year}-{month:02d}" for month in MONTHS if sales[month] == 0]
    if zero_sales:
        print(
            f"The store budget assigns CAD 0 to {', '.join(zero_sales)} because sales were zero. "
            "If the store will be open in those months, review the Ontario budget column.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
