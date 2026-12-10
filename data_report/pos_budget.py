"""Split a restaurant sales target using its POS history and the Ontario benchmark."""

import argparse
import csv
import re
import sys
from calendar import monthrange
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path

from .analysis import MONTHS, SERIES, analyze
from .budget import allocate_annual_budget, annual_budget_shares
from .data import SERIES_LABELS, load_snapshot


_REFERENCE_MONTH = re.compile(
    r"([0-9]{4})-(0[1-9]|1[0-2])(?:-([0-9]{2})(?:T00:00:00(?:\.0+)?)?)?"
)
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


def _header_name(field):
    return "_".join(field.casefold().split())


@contextmanager
def _monthly_csv(path):
    # Keep invalid bytes until parsing can identify their row and column.
    try:
        with path.open(encoding="utf-8-sig", errors="surrogateescape", newline="") as stream:
            records = _records(stream)
            header_line, header = next(records, (1, []))
            yield records, header_line, [field.strip() for field in header]
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error


def _column(header, line, field, flag=None, required=True):
    selected = _header_name(field)
    matches = [index for index, name in enumerate(header) if selected and _header_name(name) == selected]
    if len(matches) > 1:
        raise ValueError(f"{_cell(line, matches[1], field)}: duplicate header. Keep one column with this name.")
    if matches:
        return matches[0]
    if required:
        fix = f"Add a comma-separated column named {field!r}"
        if flag:
            fix += f" or select an existing header with {flag}"
        raise ValueError(f"line {line}, column {field!r}: missing required header. {fix}.")
    return None


def _calendar_rows(records, header_line, header, month_column, month_field):
    year = None
    seen = set()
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
        month_cell = _cell(line, month_column, month_field)
        if not reference:
            raise ValueError(f"{month_cell}: missing month. Enter the month in YYYY-MM format.")
        period = _REFERENCE_MONTH.fullmatch(reference)
        if period is None or period[1] == "0000":
            raise ValueError(f"{month_cell}: use YYYY-MM or an ISO month-end date at midnight.")
        row_year, raw_month, day = period.groups()
        month = int(raw_month)
        if day is not None and int(day) != monthrange(int(row_year), month)[1]:
            raise ValueError(f"{month_cell}: use the last day of the reporting month or YYYY-MM.")
        reference = f"{row_year}-{raw_month}"
        if year is None:
            year = row_year
        if row_year != year:
            raise ValueError(
                f"{month_cell}: expected a month in {year}, found {reference}. "
                "Supply rows from one calendar year."
            )
        if month in seen:
            raise ValueError(f"{month_cell}: duplicate month {reference}. Keep one row per month.")
        seen.add(month)
        yield line, row, int(year), month

    month_header = _cell(header_line, month_column, month_field)
    if year is None:
        raise ValueError(f"{month_header}: expected 12 monthly rows. Add one row for each month of a calendar year.")
    missing = [f"{year}-{month:02d}" for month in MONTHS if month not in seen]
    if missing:
        raise ValueError(f"{month_header}: missing months {', '.join(missing)}. Add one row per missing month.")


def _read_amount(raw_amount, cell):
    if not raw_amount:
        raise ValueError(f"{cell}: missing amount. Enter net sales before tax, or 0 if closed.")
    amount = _AMOUNT.fullmatch(raw_amount)
    if not amount:
        raise ValueError(f"{cell}: enter a nonnegative CAD amount with up to two decimals, such as 1200.50.")
    dollars, cents = amount.groups()
    try:
        whole_dollars = int(dollars.replace(",", ""))
    except ValueError as error:
        raise ValueError(f"{cell}: amount has too many digits. Check the exported sales.") from error
    return whole_dollars * 100 + int((cents or "").ljust(2, "0"))


def _read_days(value, cell, year, month):
    limit = monthrange(year, month)[1]
    fix = f"Enter a whole number from 0 to {limit} for {year:04d}-{month:02d}. Use 0 if closed."
    if not value:
        raise ValueError(f"{cell}: missing day count. {fix}")
    digits = value.lstrip("0") or "0"
    if not re.fullmatch(r"[0-9]+", value) or len(digits) > 2 or int(digits) > limit:
        raise ValueError(f"{cell}: invalid day count {value!r}. {fix}")
    return int(digits)


def _check_plan(planned_days, sales, days_open, cell):
    if not any(planned_days.values()):
        raise ValueError(f"{cell}: all planned months are closed. Enter days open for at least one month.")
    if not any(planned_days[m] and (sales[m] or not days_open[m]) for m in MONTHS):
        raise ValueError(
            f"{cell}: the store projects zero annual sales. "
            "Check the sales and day counts, or include an open month with a positive sales basis."
        )


def _read_monthly_sales(path, month_field, amount_field, days_field, plan_file, plan_year):
    with _monthly_csv(path) as (records, header_line, header):
        month_column = _column(header, header_line, month_field, "--month-column")
        amount_column = _column(header, header_line, amount_field, "--sales-column")
        plan_column = _column(header, header_line, "planned_days", required=False)
        days_name = "days_open" if days_field is None else days_field
        days_column = _column(
            header, header_line, days_name, "--days-open-column",
            required=days_field is not None or plan_column is not None or plan_file is not None,
        )
        if plan_file is not None and plan_column is not None:
            cell = _cell(header_line, plan_column, "planned_days")
            raise ValueError(f"{cell}: two plans supplied. Use either the planned_days column or --planned-days.")
        selected = set()
        for column in (month_column, amount_column, days_column, plan_column):
            if column is None:
                continue
            if column in selected:
                cell = _cell(header_line, column, header[column])
                raise ValueError(f"{cell}: column selected twice. Use distinct headers for each input.")
            selected.add(column)

        sales = {}
        days_open = {}
        planned_days = {}
        for line, row, year, month in _calendar_rows(records, header_line, header, month_column, month_field):
            amount_cell = _cell(line, amount_column, amount_field)
            sales[month] = _read_amount(row[amount_column].strip(), amount_cell)
            if days_column is not None:
                days_cell = _cell(line, days_column, days_name)
                days_open[month] = _read_days(row[days_column].strip(), days_cell, year, month)
                if not days_open[month] and sales[month]:
                    raise ValueError(
                        f"{days_cell}: zero days open with positive net sales. "
                        f"Correct the day count or set {amount_field!r} to 0 if closed."
                    )
            if plan_column is not None:
                plan_cell = _cell(line, plan_column, "planned_days")
                scheduled_year = plan_year or year + 1
                if scheduled_year > 9999:
                    raise ValueError(
                        f"{plan_cell}: the following year is out of range. "
                        "Set --plan-year or use --planned-days with explicit months."
                    )
                planned_days[month] = _read_days(row[plan_column].strip(), plan_cell, scheduled_year, month)
            elif days_column is not None and plan_file is None and plan_year is not None:
                limit = monthrange(plan_year, month)[1]
                if days_open[month] > limit:
                    raise ValueError(
                        f"{days_cell}: cannot reuse {days_open[month]} open days in "
                        f"{plan_year:04d}-{month:02d}, which has {limit} days. "
                        "Supply a schedule with --planned-days or choose a different --plan-year."
                    )

        if not any(sales.values()):
            amount_header = _cell(header_line, amount_column, amount_field)
            raise ValueError(
                f"{amount_header}: annual net sales must be greater than zero. "
                "Use a year with at least one positive sales month."
            )
        if plan_column is not None:
            _check_plan(planned_days, sales, days_open, _cell(header_line, plan_column, "planned_days"))
        return year, sales, days_open, planned_days


def _read_planned_days(path, sales, days_open, plan_year):
    with _monthly_csv(path) as (records, header_line, header):
        month_column = _column(header, header_line, "month")
        days_column = _column(header, header_line, "planned_days")
        planned_days = {}
        for line, row, year, month in _calendar_rows(records, header_line, header, month_column, "month"):
            if plan_year is not None and year != plan_year:
                month_cell = _cell(line, month_column, "month")
                raise ValueError(
                    f"{month_cell}: expected a month in {plan_year:04d}, found {year:04d}-{month:02d}. "
                    f"Update the plan months or use --plan-year {year:04d}."
                )
            cell = _cell(line, days_column, "planned_days")
            planned_days[month] = _read_days(row[days_column].strip(), cell, year, month)
        _check_plan(planned_days, sales, days_open, _cell(header_line, days_column, "planned_days"))
        return year, planned_days


def _percent(share):
    return f"{float(round(100 * share, 4)):.4f}"


def _two_decimals(value):
    whole, decimals = divmod(round(value * 100), 100)
    return f"{whole}.{decimals:02d}"


def _shares(weights):
    total = sum(weights.values())
    return {month: weight / total for month, weight in weights.items()}


def _daily_budget(benchmark, sales, days_open, planned_days):
    ontario_rates = {month: benchmark.daily_profile[month].median for month in MONTHS}
    historic_days = sum(days_open.values())
    store_average = Fraction(sum(sales.values()), 100 * historic_days)
    # Compare both shapes over the same historical schedule.
    ontario_average = sum(rate * days_open[month] for month, rate in ontario_rates.items()) / historic_days
    store_rates = {
        month: Fraction(sales[month], 100 * days_open[month])
        for month in MONTHS if days_open[month]
    }
    budget_rates = {
        month: store_rates.get(month, rate * store_average / ontario_average)
        for month, rate in ontario_rates.items()
    }
    store_shares = _shares({month: budget_rates[month] * planned_days[month] for month in MONTHS})
    ontario_shares = _shares({month: ontario_rates[month] * planned_days[month] for month in MONTHS})
    daily_rows = {}
    for month in MONTHS:
        actual, planned = days_open[month], planned_days[month]
        status = [] if actual else ["historical_closed"]
        if not planned:
            status.append("planned_closed")
        elif not actual:
            status.append("ontario_fallback")
        daily_rows[month] = (
            actual, planned,
            _two_decimals(store_rates[month]) if actual else "",
            _two_decimals(100 * store_rates[month] / store_average) if actual else "",
            _two_decimals(100 * ontario_rates[month] / ontario_average),
            _two_decimals(budget_rates[month]) if actual or planned else "",
            "|".join(status) or "open",
        )
    return store_shares, ontario_shares, daily_rows


def _write_budget(output, year, sales, series, target, benchmark, budget_year, days_open, planned_days):
    if days_open:
        store_shares, ontario_shares, daily_rows = _daily_budget(benchmark, sales, days_open, planned_days)
    else:
        ontario_shares = annual_budget_shares(benchmark.monthly_profile)
        store_shares = _shares({month: Fraction(amount) for month, amount in sales.items()})
    store_budget = allocate_annual_budget(store_shares, target)
    ontario_budget = allocate_annual_budget(ontario_shares, target)

    writer = csv.writer(output, lineterminator="\n")
    header = ("source_month", "net_sales_cad", "store_share_pct", "ontario_share_pct",
              "share_gap_pp", "store_budget_cad", "ontario_budget_cad")
    if budget_year is not None:
        header += ("budget_month", "series", "budget_gap_cad", "basis")
    if days_open:
        header += ("days_open", "planned_days", "store_sales_per_open_day_cad", "store_daily_index",
                   "ontario_daily_index", "budget_basis_cad_per_day", "status")
    writer.writerow(header)
    for month in MONTHS:
        dollars, cents = divmod(sales[month], 100)
        store = store_shares[month]
        ontario = ontario_shares[month]
        row = (f"{year:04d}-{month:02d}", f"{dollars}.{cents:02d}", _percent(store),
               _percent(ontario), _percent(store - ontario), store_budget[month], ontario_budget[month])
        if budget_year is not None:
            basis = "sales_per_open_day" if days_open else "monthly_sales"
            row += (f"{budget_year:04d}-{month:02d}", series, store_budget[month] - ontario_budget[month], basis)
        if days_open:
            row += daily_rows[month]
        writer.writerow(row)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sales_csv", type=Path, help="CSV with month and net_sales_cad columns.")
    value_options = [
        parser.add_argument("--series", action="append", choices=SERIES, required=True,
                            help="Ontario restaurant format."),
        parser.add_argument("--annual-budget-cad", action="append", type=int, required=True,
                            help="Target in whole CAD dollars."),
        parser.add_argument("--month-column", action="append", help="POS header for YYYY-MM or ISO month-end dates."),
        parser.add_argument("--sales-column", action="append", help="POS header for net sales before tax in CAD."),
        parser.add_argument("--days-open-column", action="append",
                            help="POS header for actual days open (default: days_open)."),
        parser.add_argument("--plan-year", action="append", type=int, metavar="YEAR",
                            help="Calendar year for budget months. Must match a separate --planned-days file."),
        parser.add_argument("--planned-days", action="append", type=Path, metavar="FILE",
                            help="Separate CSV with month and planned_days, one row per month in the plan year."),
    ]
    parser.add_argument("--details", action="store_true", help="Explain the budget basis on standard error.")
    args = parser.parse_args(argv)
    for option in value_options:
        values = getattr(args, option.dest)
        if values is None:
            continue
        selections = [_header_name(value) for value in values] if option.dest.endswith("_column") else values
        for value, selection in zip(values[1:], selections[1:]):
            if selection != selections[0]:
                flag = option.option_strings[0]
                parser.error(
                    f"{args.sales_csv}: conflicting values for {flag}: {str(values[0])!r} and {str(value)!r}. "
                    f"Keep one value for {flag}."
                )
        setattr(args, option.dest, values[-1])
    if args.annual_budget_cad < 0:
        parser.error("--annual-budget-cad must be nonnegative")
    if args.plan_year is not None and not 1 <= args.plan_year <= 9999:
        parser.error("--plan-year must be a calendar year from 1 to 9999")
    try:
        year, sales, days_open, planned_days = _read_monthly_sales(
            args.sales_csv,
            "month" if args.month_column is None else args.month_column,
            "net_sales_cad" if args.sales_column is None else args.sales_column,
            args.days_open_column, args.planned_days, args.plan_year,
        )
        budget_year = args.plan_year
        if args.planned_days is not None:
            budget_year, planned_days = _read_planned_days(args.planned_days, sales, days_open, args.plan_year)
        elif planned_days:
            budget_year = args.plan_year or year + 1
        elif days_open:
            budget_year = args.plan_year or year
            planned_days = days_open

        snapshot = Path(__file__).resolve().parents[1] / "data"
        benchmark = analyze(load_snapshot(snapshot).sales)[args.series]
        if budget_year is not None or args.details:
            restaurant_format = next(
                label.split(" [", 1)[0].lower() for label, series in SERIES_LABELS.items() if series == args.series
            )
            basis = "sales per open day" if days_open else "monthly sales totals"
            print(f"Split CAD {args.annual_budget_cad:,} across 12 months for {restaurant_format} using {basis}.",
                  file=sys.stderr)
        if args.details:
            if days_open:
                print(
                    "Ontario rates use calendar days. Both daily indexes use the store's historical open "
                    "days as weights. Reopened months use Ontario rates scaled to historical store sales. "
                    "Each budget weights its rates by the planned days.",
                    file=sys.stderr,
                )
            else:
                print("Store shares use the input year's sales. Ontario shares use 2022–2025 monthly medians.",
                      file=sys.stderr)
        _write_budget(sys.stdout, year, sales, args.series, args.annual_budget_cad,
                      benchmark, budget_year, days_open, planned_days)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    zero_sales = [f"{year}-{month:02d}" for month in MONTHS if sales[month] == 0]
    if zero_sales and not days_open:
        print(
            f"The store budget assigns CAD 0 to {', '.join(zero_sales)} because sales were zero. "
            "If the store will be open in those months, review the Ontario budget column.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
