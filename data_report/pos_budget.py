"""Split a restaurant sales target using its POS history and a Canadian sales benchmark."""

import argparse
import csv
import re
import sys
from calendar import monthrange
from contextlib import contextmanager
from datetime import date
from fractions import Fraction
from html import escape
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory

from .analysis import MONTHS, SERIES, analyze, sales_shares_for_year
from .budget import allocate_annual_budget, annual_budget_shares, load_budget_benchmark, parse_annual_budget_cad
from .data import DEFAULT_REGION, REGIONS, SERIES_LABELS, load_snapshot


_REFERENCE_MONTH = re.compile(
    r"([0-9]{4})-(0[1-9]|1[0-2])(?:-([0-9]{2})(?:T00:00:00(?:\.0+)?)?)?"
)
_NAMED_MONTH = re.compile(r"([a-z]+)(?:[ \t\u00a0\u202f]+([0-9]{4})|-([0-9]{2}|[0-9]{4}))")
_MONTH_NAMES = {
    spelling: month
    for month, name in enumerate(
        "january february march april may june july august september october november december".split(), 1,
    )
    for spelling in (name, name[:3])
}
_MONTH_NAMES["sept"] = _MONTH_NAMES["sep"]
_AMOUNT = re.compile(r"\$?([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.([0-9]{1,2}))?")
_UNNAMED_SALES_VALUE_FIX = (
    'Check the export and quote amounts containing commas, such as "1,234.50". '
    'Add a header if this is a separate column.'
)
_INVALID_CSV_BYTE = re.compile("[\udc00\udc80-\udcff]")
_YEAR_FIRST_DATE = re.compile(r"([0-9]{4})([-/])([0-9]{1,2})\2([0-9]{1,2})")
_MONTH_FIRST_DATE = re.compile(r"([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})")
_BUDGET_MONTH = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])")
_SALES_MONTH_HEADERS = ("Report Month", "Sales Month")
_NET_SALES_HEADERS = ("Net Sales (CAD)", "Net Sales", "Net Sales CAD")
_LOCATION_HEADERS = (
    "Store ID", "Budget month", "Planned open days", "Store budget (CAD)", "Ontario budget (CAD)",
    "Store minus Ontario (CAD)", "Restaurant format", "Sales history month",
    "Historical open days", "Budget basis",
)
_LOCATION_ANNUAL_HEADERS = ("Store ID", "Annual target (CAD)", "Store budget (CAD)", "Ontario budget (CAD)")
_COMPARISON_AMOUNTS = ("Original (CAD)", "Adjusted (CAD)", "Change (CAD)")
_REVISION_HEADERS = (
    "Store ID", "Budget month", "Status", "Planned open days", "Store budget (CAD)",
)
_REVISION_ANNUAL_HEADERS = ("Store ID", "Annual target (CAD)", "Store budget (CAD)")
_FORMAT_NAMES = {"full_service": "Full service", "limited_service": "Limited service"}


def _records(stream):
    # Mark NUL bytes so older CSV readers can still identify the affected field.
    lines = (line.replace("\x00", "\udc00") for line in stream)
    reader = csv.reader(lines, strict=True, skipinitialspace=True)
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
            invalid = _INVALID_CSV_BYTE.search(value)
            if invalid:
                issue = "unexpected NUL byte (often UTF-16)" if invalid[0] == "\udc00" else "invalid UTF-8"
                raise ValueError(f"line {line}, column {column}: {issue}. Re-export as UTF-8 CSV.")
        if any(value.strip() for value in row):
            yield line, row


def _cell(line, column, field):
    return f"line {line}, column {column + 1} ({field!r})"


def _header_name(field):
    return "_".join(field.casefold().split())


@contextmanager
def _csv_input(path):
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


def _monthly_column(header, line, requested, default, flag, aliases):
    field = default if requested is None else requested[-1]
    names = (default, *aliases) if requested is None else requested
    accepted = {_header_name(name) for name in names} - {""}
    candidates = [index for index, name in enumerate(header) if _header_name(name) in accepted]
    exact = [index for index in candidates if header[index] == field.strip()]
    if requested is not None and len(requested) > 1:
        spellings = {name.strip() for name in requested}
        selected = [index for index in candidates if header[index] in spellings]
        if len({header[index] for index in selected}) > 1:
            choices = ", ".join(f"column {index + 1} ({header[index]!r})" for index in selected)
            raise ValueError(
                f"line {line}: conflicting values for {flag} match different headers ({choices}). "
                f"Keep one value for {flag}."
            )
    matches = exact or candidates
    if len(matches) > 1:
        fields = [header[index] for index in matches]
        if len({_header_name(name) for name in fields}) == 1:
            raise ValueError(f"{_cell(line, matches[1], field)}: duplicate header. Keep one column with this name.")
        choices = ", ".join(f"column {index + 1} ({header[index]!r})" for index in matches)
        raise ValueError(f"line {line}: ambiguous headers for {field!r}: {choices}. Choose one with {flag}.")
    if matches:
        column = matches[0]
        adapted = len(candidates) > 1 or (requested is None and header[column] != default)
        return column, adapted
    return _column(header, line, field, flag), False


def _check_unnamed_values(line, row, unnamed, fix):
    for column in unnamed:
        if row[column].strip():
            raise ValueError(f"line {line}, column {column + 1}: value under an empty header. {fix}")


def _sized_rows(records, header, *, unnamed_value_fix=None):
    unnamed = [column for column, name in enumerate(header) if not name] if unnamed_value_fix else ()
    for line, row in records:
        if len(row) < len(header):
            for column in range(len(row), len(header)):
                if header[column]:
                    raise ValueError(
                        f"{_cell(line, column, header[column])}: missing field. Match the columns in the header."
                    )
            row.extend([""] * (len(header) - len(row)))
        if len(row) > len(header):
            raise ValueError(
                f"line {line}, column {len(header) + 1}: extra field. "
                "Match the columns in the header and quote amounts with thousands separators."
            )
        if unnamed:
            _check_unnamed_values(line, row, unnamed, unnamed_value_fix)
        yield line, row


def _reporting_month(reference, cell):
    if not reference:
        raise ValueError(f"{cell}: missing month. Enter the month in YYYY-MM format.")
    if re.fullmatch(r"[0-9]{6}", reference):
        reference = f"{reference[:4]}-{reference[4:]}"
    iso = _REFERENCE_MONTH.fullmatch(reference)
    named = _NAMED_MONTH.fullmatch(reference.casefold())
    month_first = _MONTH_FIRST_DATE.fullmatch(reference)
    day = None
    if iso:
        year, month = int(iso[1]), int(iso[2])
        day = iso[3]
    elif named:
        month = _MONTH_NAMES.get(named[1], 0)
        raw_year = named[2] or named[3]
        year = int(raw_year) + (2000 if len(raw_year) == 2 else 0)
    elif month_first:
        year, month = int(month_first[3]), int(month_first[1])
        day = month_first[2]
    else:
        year = month = 0
    if not year or not 1 <= month <= 12:
        raise ValueError(
            f"{cell}: use YYYY-MM, YYYYMM, a month name such as Jan 2025 or Jan-25, "
            "or a month-end date in ISO format at midnight or M/D/YYYY format."
        )
    if day is not None and int(day) != monthrange(year, month)[1]:
        raise ValueError(f"{cell}: use the last day of the reporting month or YYYY-MM.")
    return year, month, iso is None


def _calendar_rows(records, header_line, header, month_column, month_field, *, unnamed_value_fix):
    year = None
    seen = set()
    for line, row in _sized_rows(records, header, unnamed_value_fix=unnamed_value_fix):
        month_cell = _cell(line, month_column, month_field)
        row_year, month, new_label = _reporting_month(row[month_column].strip(), month_cell)
        reference = f"{row_year:04d}-{month:02d}"
        if year is None:
            year = row_year
        if row_year != year:
            raise ValueError(
                f"{month_cell}: expected a month in {year:04d}, found {reference}. "
                "Supply rows from one calendar year."
            )
        if month in seen:
            raise ValueError(f"{month_cell}: duplicate month {reference}. Keep one row per month.")
        seen.add(month)
        yield line, row, year, month, new_label

    month_header = _cell(header_line, month_column, month_field)
    if year is None:
        raise ValueError(f"{month_header}: expected 12 monthly rows. Add one row for each month of a calendar year.")
    missing = [f"{year:04d}-{month:02d}" for month in MONTHS if month not in seen]
    if missing:
        raise ValueError(f"{month_header}: missing months {', '.join(missing)}. Add one row per missing month.")


def _read_amount(raw_amount, cell, *, signed=False):
    if not raw_amount:
        raise ValueError(
            f"{cell}: missing amount. Recover net sales before tax from the POS records. "
            "Enter 0 only for confirmed zero sales."
        )
    direction = 1
    if signed:
        if raw_amount.startswith("-"):
            raw_amount, direction = raw_amount[1:], -1
        elif raw_amount.startswith("(") and raw_amount.endswith(")"):
            raw_amount, direction = raw_amount[1:-1], -1
    amount = _AMOUNT.fullmatch(raw_amount)
    if not amount:
        fix = ('Use a decimal point, remove any grouping spaces, and quote amounts containing commas, '
               'such as "1,234.50".')
        if signed:
            raise ValueError(f"{cell}: enter a CAD amount with up to two decimals, such as 1200.50 or -20.50. {fix}")
        raise ValueError(f"{cell}: enter a nonnegative CAD amount with up to two decimals, such as 1200.50. {fix}")
    dollars, cents = amount.groups()
    try:
        whole_dollars = int(dollars.replace(",", ""))
    except ValueError as error:
        raise ValueError(f"{cell}: amount has too many digits. Check the exported sales.") from error
    return direction * (whole_dollars * 100 + int((cents or "").ljust(2, "0")))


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


def _read_monthly_sales(path, month_options, amount_options, days_field, plan_file, plan_year):
    with _csv_input(path) as (records, header_line, header):
        if len(header) == 1 and ";" in header[0]:
            raise ValueError(
                f"line {header_line}, column 1: found a semicolon in a single header field. "
                "Re-export with a comma as the field delimiter and a decimal point in amounts."
            )
        month_column, month_adapted = _monthly_column(
            header, header_line, month_options, "month", "--month-column", _SALES_MONTH_HEADERS,
        )
        amount_column, amount_adapted = _monthly_column(
            header, header_line, amount_options, "net_sales_cad", "--sales-column", _NET_SALES_HEADERS,
        )
        month_field, amount_field = header[month_column], header[amount_column]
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
        adapted = month_adapted or amount_adapted
        for line, row, year, month, new_label in _calendar_rows(
            records, header_line, header, month_column, month_field, unnamed_value_fix=_UNNAMED_SALES_VALUE_FIX,
        ):
            adapted = adapted or new_label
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
        return year, sales, days_open, planned_days, (month_field, amount_field), adapted


def _read_planned_days(path, sales, days_open, plan_year):
    with _csv_input(path) as (records, header_line, header):
        month_column = _column_from(header, header_line, "month", "Report Month")
        days_column = _column_from(header, header_line, "planned_days", "Planned Open Days")
        month_field = header[month_column]
        days_field = header[days_column]
        planned_days = {}
        for line, row, year, month, _ in _calendar_rows(
            records, header_line, header, month_column, month_field,
            unnamed_value_fix="Check the delimiters and use whole day counts. Add a header for a separate column.",
        ):
            if plan_year is not None and year != plan_year:
                month_cell = _cell(line, month_column, month_field)
                raise ValueError(
                    f"{month_cell}: expected a month in {plan_year:04d}, found {year:04d}-{month:02d}. "
                    f"Update the plan months or use --plan-year {year:04d}."
                )
            cell = _cell(line, days_column, days_field)
            planned_days[month] = _read_days(row[days_column].strip(), cell, year, month)
        _check_plan(planned_days, sales, days_open, _cell(header_line, days_column, days_field))
        return year, planned_days


def _percent(share):
    return f"{float(round(100 * share, 4)):.4f}"


def _two_decimals(value):
    whole, decimals = divmod(round(value * 100), 100)
    return f"{whole}.{decimals:02d}"


def _shares(weights):
    total = sum(weights.values())
    return {month: weight / total for month, weight in weights.items()}


def _daily_budget_rates(benchmark, sales, days_open):
    benchmark_rates = {month: benchmark.daily_profile[month].median for month in MONTHS}
    historic_days = sum(days_open.values())
    store_average = Fraction(sum(sales.values()), 100 * historic_days)
    # Compare both shapes over the same historical schedule.
    benchmark_average = sum(rate * days_open[month] for month, rate in benchmark_rates.items()) / historic_days
    store_rates = {
        month: Fraction(sales[month], 100 * days_open[month])
        for month in MONTHS if days_open[month]
    }
    budget_rates = {
        month: store_rates.get(month, rate * store_average / benchmark_average)
        for month, rate in benchmark_rates.items()
    }
    return benchmark_rates, store_rates, budget_rates, store_average, benchmark_average


def _daily_budget(benchmark, sales, days_open, planned_days, *, fallback_status="ontario_fallback"):
    benchmark_rates, store_rates, budget_rates, store_average, benchmark_average = _daily_budget_rates(
        benchmark, sales, days_open,
    )
    store_shares = _shares({month: budget_rates[month] * planned_days[month] for month in MONTHS})
    benchmark_shares = _shares({month: benchmark_rates[month] * planned_days[month] for month in MONTHS})
    daily_rows = {}
    for month in MONTHS:
        actual, planned = days_open[month], planned_days[month]
        status = [] if actual else ["historical_closed"]
        if not planned:
            status.append("planned_closed")
        elif not actual:
            status.append(fallback_status)
        daily_rows[month] = (
            actual, planned,
            _two_decimals(store_rates[month]) if actual else "",
            _two_decimals(100 * store_rates[month] / store_average) if actual else "",
            _two_decimals(100 * benchmark_rates[month] / benchmark_average),
            _two_decimals(budget_rates[month]) if actual or planned else "",
            "|".join(status) or "open",
        )
    return store_shares, benchmark_shares, daily_rows


def _write_budget(output, year, sales, series, target, benchmark, budget_year, days_open, planned_days, *,
                  region, source_year=None):
    benchmark_column = "ontario" if region == DEFAULT_REGION else "benchmark"
    if days_open:
        store_shares, benchmark_shares, daily_rows = _daily_budget(
            benchmark, sales, days_open, planned_days, fallback_status=f"{benchmark_column}_fallback",
        )
    else:
        benchmark_shares = (annual_budget_shares(benchmark.monthly_profile) if source_year is None
                            else sales_shares_for_year(benchmark, source_year))
        store_shares = _shares({month: Fraction(amount) for month, amount in sales.items()})
    store_budget = allocate_annual_budget(store_shares, target)
    benchmark_budget = allocate_annual_budget(benchmark_shares, target)

    writer = csv.writer(output, lineterminator="\n")
    header = ("source_month", "net_sales_cad", "store_share_pct", f"{benchmark_column}_share_pct",
              "share_gap_pp", "store_budget_cad", f"{benchmark_column}_budget_cad")
    if budget_year is not None:
        header += ("budget_month", "series", "budget_gap_cad", "basis")
    if days_open:
        header += ("days_open", "planned_days", "store_sales_per_open_day_cad", "store_daily_index",
                   f"{benchmark_column}_daily_index", "budget_basis_cad_per_day", "status")
    if region != DEFAULT_REGION:
        header += ("benchmark_region",)
    if source_year is not None:
        header += ("benchmark_source_year",)
    writer.writerow(header)
    for month in MONTHS:
        dollars, cents = divmod(sales[month], 100)
        store = store_shares[month]
        reference_share = benchmark_shares[month]
        row = (f"{year:04d}-{month:02d}", f"{dollars}.{cents:02d}", _percent(store),
               _percent(reference_share), _percent(store - reference_share), store_budget[month], benchmark_budget[month])
        if budget_year is not None:
            basis = "sales_per_open_day" if days_open else "monthly_sales"
            row += (f"{budget_year:04d}-{month:02d}", series, store_budget[month] - benchmark_budget[month], basis)
        if days_open:
            row += daily_rows[month]
        if region != DEFAULT_REGION:
            row += (region,)
        if source_year is not None:
            row += (source_year,)
        writer.writerow(row)


def _location_column(header, line):
    for field in ("Store ID", "Location"):
        column = _column(header, line, field, required=False)
        if column is not None:
            return column
    raise ValueError(f"line {line}, column 'Store ID': missing required header. Use Store ID or Location.")


def _location_key(row, column, cell):
    key = row[column]
    if not key.strip():
        raise ValueError(f"{cell}: missing store ID. Enter the same store ID in both files.")
    return key


def _location_date(value, cell, *, monthly=False):
    value = value.strip()
    month = _BUDGET_MONTH.fullmatch(value) if monthly else None
    year_first = _YEAR_FIRST_DATE.fullmatch(value)
    month_first = _MONTH_FIRST_DATE.fullmatch(value)
    try:
        if month:
            return date(int(month[1]), int(month[2]), 1)
        if year_first:
            return date(int(year_first[1]), int(year_first[3]), int(year_first[4]))
        if month_first:
            return date(int(month_first[3]), int(month_first[1]), int(month_first[2]))
    except ValueError:
        pass
    formats = ("YYYY-MM, " if monthly else "") + "YYYY-MM-DD, YYYY/MM/DD, or month-first M/D/YYYY"
    fix = f"Enter a valid date in {formats}."
    if "/" in value and not year_first:
        fix += " Convert day-first dates to YYYY-MM-DD before retrying."
    raise ValueError(f"{cell}: invalid date {value!r}. {fix}")


def _require_location_months(values, year, key, cell, fix):
    missing = [f"{year:04d}-{month:02d}" for month in MONTHS if month not in values]
    if missing:
        raise ValueError(f"{cell}: store {key!r} is missing {', '.join(missing)}. {fix}")


def _column_from(header, line, *fields, required=True):
    for field in fields:
        column = _column(header, line, field, required=False)
        if column is not None:
            return column
    if required:
        options = ", ".join(repr(field) for field in fields)
        raise ValueError(f"line {line}, column {fields[0]!r}: missing required header. Use one of {options}.")
    return None


def _read_location_sales(path, *, on_day=None):
    with _csv_input(path) as (records, header_line, header):
        location = _column_from(header, header_line, "Store ID", "Location", "Location ID")
        day = _column_from(header, header_line, "Business Date", "Date")
        amount = _column_from(header, header_line, *_NET_SALES_HEADERS)
        trading = _column_from(header, header_line, "Trading Day", "Open/Closed", required=on_day is None)
        uses_open_closed = trading is not None and _header_name(header[trading]) == "open/closed"
        word_status = uses_open_closed or on_day is not None
        year = None
        stores = {}
        seen_days = set()
        unnamed_value_fix = _UNNAMED_SALES_VALUE_FIX if uses_open_closed and on_day is None else None
        for line, row in _sized_rows(records, header, unnamed_value_fix=unnamed_value_fix):
            key = _location_key(row, location, _cell(line, location, header[location]))
            date_cell = _cell(line, day, header[day])
            business_date = _location_date(row[day], date_cell)
            year = year or business_date.year
            if business_date.year != year:
                raise ValueError(f"{date_cell}: expected {year:04d}. Use one POS calendar year for all stores.")
            store_day = key, business_date
            if store_day in seen_days:
                raise ValueError(f"{date_cell}: duplicate date for store {key!r}. Export one row per store and date.")
            seen_days.add(store_day)

            amount_cell = _cell(line, amount, header[amount])
            value = _read_amount(row[amount].strip(), amount_cell)
            if trading is None and value == 0:
                raise ValueError(
                    f"{amount_cell}: a zero-sales row needs an opening status. "
                    "Add a Trading Day or Open/Closed column and mark each row Open or Closed (1 or 0)."
                )
            trading_day = "1"
            if trading is not None:
                trading_day = row[trading].strip()
                trading_cell = _cell(line, trading, header[trading])
                if word_status:
                    trading_day = {"open": "1", "closed": "0"}.get(trading_day.casefold(), trading_day)
                if trading_day not in ("0", "1"):
                    fix = "Enter Open, Closed, 1, or 0." if word_status else "enter 1 for an open day or 0 for a closed day."
                    raise ValueError(f"{trading_cell}: {fix}")
                if trading_day == "0" and value:
                    fix = "Correct sales or mark the day open." if uses_open_closed else "Correct sales or enter 1."
                    raise ValueError(f"{trading_cell}: positive net sales on a closed day. {fix}")
            if on_day is not None and trading_day == "1":
                on_day(key, business_date, value)
            sales, days_open = stores.setdefault(key, ({}, {}))
            month = business_date.month
            sales[month] = sales.get(month, 0) + value
            days_open[month] = days_open.get(month, 0) + int(trading_day)

        date_header = _cell(header_line, day, header[day])
        if not stores:
            raise ValueError(f"{date_header}: no daily sales rows. Export a calendar year of store sales.")
        for key, (sales, _) in stores.items():
            _require_location_months(sales, year, key, date_header, "Add daily records for each missing month.")
            if not any(sales.values()):
                cell = _cell(header_line, amount, header[amount])
                raise ValueError(f"{cell}: store {key!r} has no annual sales. Use a year with positive sales.")
    return year, stores


def _read_location_plan(path, stores, *, revision=False):
    with _csv_input(path) as (records, header_line, header):
        location = _location_column(header, header_line)
        period = _column(header, header_line, "Budget Month")
        days = _column(header, header_line, "Planned Open Days")
        target = None if revision else _column(header, header_line, "Annual Target (CAD)")
        format_column = _column(header, header_line, "Restaurant Format", required=not revision)
        year = None
        plans = {}
        for line, row in _sized_rows(records, header):
            key_cell = _cell(line, location, header[location])
            key = _location_key(row, location, key_cell)
            if key not in stores:
                raise ValueError(f"{key_cell}: no POS sales for store {key!r}. Match a store ID in the POS file.")
            month_cell = _cell(line, period, header[period])
            planned_date = _location_date(row[period], month_cell, monthly=True)
            year = year or planned_date.year
            if planned_date.year != year:
                raise ValueError(f"{month_cell}: expected {year:04d}. Use one plan calendar year for all stores.")
            month = planned_date.month
            open_days = _read_days(row[days].strip(), _cell(line, days, header[days]), year, month)

            dollars = None
            if target is not None:
                target_cell = _cell(line, target, header[target])
                target_value = row[target].strip()
                if not target_value:
                    raise ValueError(f"{target_cell}: missing target. Enter an annual target in whole CAD dollars.")
                amount = _read_amount(target_value, target_cell)
                if amount % 100:
                    raise ValueError(f"{target_cell}: enter an annual target in whole CAD dollars.")
                dollars = amount // 100
            series = "full_service"
            if format_column is not None:
                format_cell = _cell(line, format_column, header[format_column])
                series = _header_name(row[format_column].replace("-", " "))
                if series not in SERIES:
                    raise ValueError(f"{format_cell}: enter full_service or limited_service.")
            saved_series, saved_target, planned_days = plans.setdefault(key, (series, dollars, {}))
            if month in planned_days:
                raise ValueError(f"{month_cell}: duplicate month for store {key!r}. Keep one row per store and month.")
            if dollars != saved_target:
                raise ValueError(f"{target_cell}: use the same annual target for store {key!r} on every row.")
            if series != saved_series:
                raise ValueError(f"{format_cell}: use the same restaurant format for store {key!r} on every row.")
            planned_days[month] = open_days

        for key, (sales, days_open) in stores.items():
            if key not in plans:
                cell = _cell(header_line, location, header[location])
                raise ValueError(f"{cell}: missing plan for store {key!r}. Add 12 plan months for this store.")
            planned_days = plans[key][2]
            cell = _cell(header_line, period, header[period])
            _require_location_months(planned_days, year, key, cell, "Add one plan row per missing month.")
            if not revision:
                _check_plan(planned_days, sales, days_open, f"{_cell(header_line, days, header[days])}, store {key!r}")
    return year, plans


def _location_budget_rows(history_year, stores, plan_year, plans, benchmarks):
    for key in sorted(plans):
        series, target, planned_days = plans[key]
        sales, days_open = stores[key]
        store_shares, ontario_shares, _ = _daily_budget(benchmarks[series], sales, days_open, planned_days)
        store_budget = allocate_annual_budget(store_shares, target)
        ontario_budget = allocate_annual_budget(ontario_shares, target)
        monthly_rows = []
        for month in MONTHS:
            basis = "Store sales per open day"
            if not planned_days[month]:
                basis = "Closed in plan"
            elif not days_open[month]:
                basis = "Ontario rate for reopening"
            monthly_rows.append((
                key, f"{plan_year:04d}-{month:02d}", planned_days[month], store_budget[month],
                ontario_budget[month], store_budget[month] - ontario_budget[month], _FORMAT_NAMES[series],
                f"{history_year:04d}-{month:02d}", days_open[month], basis,
            ))
        annual_row = key, target, sum(store_budget.values()), sum(ontario_budget.values())
        yield monthly_rows, annual_row


def _annual_budget_path(output):
    return output.with_name(f"{output.stem}-annual.csv")


def _write_location_budget(output, annual_output, store_rows, monthly_headers, annual_headers):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".budget-", dir=output.parent) as scratch:
        pending_monthly = Path(scratch) / output.name
        pending_annual = Path(scratch) / annual_output.name
        with pending_monthly.open("w", encoding="utf-8-sig", newline="") as monthly_stream, \
                pending_annual.open("w", encoding="utf-8-sig", newline="") as annual_stream:
            monthly_writer = csv.writer(monthly_stream)
            annual_writer = csv.writer(annual_stream)
            monthly_writer.writerow(monthly_headers)
            annual_writer.writerow(annual_headers)
            for monthly_rows, annual_row in store_rows:
                monthly_writer.writerows(monthly_rows)
                annual_writer.writerow(annual_row)

        lock = output.parent / ".location-budget-lock"
        try:
            lock.mkdir()
        except FileExistsError as error:
            raise ValueError(f"{output.parent}: another budget is being saved here. Try again.") from error
        try:
            overwritten = [path for path in (output, annual_output) if path.exists() or path.is_symlink()]
            previous_annual = pending_annual.with_suffix(".bak")
            if annual_output in overwritten:
                copy2(annual_output, previous_annual, follow_symlinks=False)
            pending_annual.replace(annual_output)
            try:
                pending_monthly.replace(output)
            except OSError:
                if annual_output in overwritten:
                    previous_annual.replace(annual_output)
                else:
                    annual_output.unlink()
                raise
        finally:
            lock.rmdir()
        return overwritten


def _build_location_budget(sales_csv, plan, output, details):
    annual_output = _annual_budget_path(output)
    try:
        inputs = sales_csv.resolve(), plan.resolve()
        for path in (output, annual_output):
            if path.resolve() in inputs:
                raise ValueError(f"{path}: output would replace an input file. Choose a different --output path.")
            if path.is_dir():
                raise ValueError(f"{path}: output path is a directory. Choose a different --output path.")
        history_year, stores = _read_location_sales(sales_csv)
        plan_year, plans = _read_location_plan(plan, stores)
        snapshot = Path(__file__).resolve().parents[1] / "data"
        benchmarks = analyze(load_snapshot(snapshot).sales)
        rows = _location_budget_rows(history_year, stores, plan_year, plans, benchmarks)
        overwritten = _write_location_budget(output, annual_output, rows, _LOCATION_HEADERS, _LOCATION_ANNUAL_HEADERS)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1

    total = sum(target for _, target, _ in plans.values())
    count = len(stores)
    store_label = "store" if count == 1 else "stores"
    print(f"Split CAD {total:,} across 12 months for {count} {store_label} using sales per open day.")
    print(f"Open {output}.")
    print(f"Open {annual_output}.", flush=True)
    if overwritten:
        print(f"Overwrote {', '.join(map(str, overwritten))}. Use --output to keep separate budgets.", file=sys.stderr)
    if details:
        print(
            "Ontario rates use 2022–2025 calendar days. Reopened months use Ontario rates scaled "
            "to historical store sales. Each budget weights its rates by the planned days.",
            file=sys.stderr,
        )
    return 0


def _revision_dollars(value, cell, *, signed=False):
    if not value:
        raise ValueError(f"{cell}: missing amount. Enter a whole CAD dollar amount, or 0.")
    cents = _read_amount(value, cell, signed=signed)
    if cents % 100:
        raise ValueError(f"{cell}: enter an amount in whole CAD dollars.")
    return cents // 100


def _read_annual_targets(path, stores, *, require_all=True):
    with _csv_input(path) as (records, header_line, header):
        location = _location_column(header, header_line)
        amount = _column(header, header_line, "Annual Target (CAD)")
        targets = {}
        for line, row in _sized_rows(records, header):
            key_cell = _cell(line, location, header[location])
            key = _location_key(row, location, key_cell)
            if key not in stores:
                source = "the opening plan" if require_all else "the store roster"
                raise ValueError(f"{key_cell}: unknown store {key!r}. Match a store ID in {source}.")
            if key in targets:
                raise ValueError(f"{key_cell}: duplicate target for store {key!r}. Keep one row per store.")
            cell = _cell(line, amount, header[amount])
            targets[key] = _revision_dollars(row[amount].strip(), cell), cell
        if not require_all and not targets:
            cell = _cell(header_line, location, header[location])
            raise ValueError(f"{cell}: no annual targets. Add one signed-off target per store to report.")
        if require_all and stores.keys() - targets.keys():
            cell = _cell(header_line, location, header[location])
            missing = ", ".join(repr(key) for key in sorted(stores.keys() - targets.keys()))
            raise ValueError(f"{cell}: missing annual targets for {missing}. Add one signed-off target per store.")
    return targets


def _read_closed_budgets(path, year, targets):
    with _csv_input(path) as (records, header_line, header):
        location = _location_column(header, header_line)
        period = _column(header, header_line, "Budget Month")
        amount = _column(header, header_line, "Closed Budget (CAD)")
        closed = {key: {} for key in targets}
        for line, row in _sized_rows(records, header):
            key_cell = _cell(line, location, header[location])
            key = _location_key(row, location, key_cell)
            if key not in closed:
                raise ValueError(f"{key_cell}: unknown store {key!r}. Match a store ID in the opening plan.")
            month_cell = _cell(line, period, header[period])
            budget_date = _location_date(row[period], month_cell, monthly=True)
            if budget_date.year != year:
                raise ValueError(f"{month_cell}: expected budget year {year:04d}. Match the year in the opening plan.")
            month = budget_date.month
            if month in closed[key]:
                raise ValueError(f"{month_cell}: duplicate closed month for store {key!r}. Keep one row per store and month.")
            cell = _cell(line, amount, header[amount])
            closed[key][month] = _revision_dollars(row[amount].strip(), cell)
            target = targets[key][0]
            if sum(closed[key].values()) > target:
                raise ValueError(f"{cell}: closed budgets for store {key!r} exceed its annual target of CAD {target:,}. "
                                 "Check the closed amounts and the signed-off target.")
    return closed


def _write_revision_markdown(output, year, history_year, inputs, store_rows, summary):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".budget-revision-", dir=output.parent) as scratch:
        pending = Path(scratch) / output.name
        with pending.open("w", encoding="utf-8", newline="\n") as stream:
            pos, plan, closed, targets = (_comparison_markdown(path.name) for path in inputs)
            print(f"# Budget revision for {year:04d}\n", file=stream)
            print(f"{summary}\n", file=stream)
            print("Amounts are in whole Canadian dollars. Difference is store budget minus annual target.", file=stream)
            print(f"POS history for {history_year:04d} is {pos}. The opening plan is {plan}. "
                  f"Closed budgets are from {closed}. Signed-off targets are from {targets}.", file=stream)
            print("Remaining budgets use historical sales per open day and planned open days. "
                  "A reopening uses a scaled 2022–2025 Ontario rate.", file=stream)
            print("\n| Store ID | Month | Status | Planned open days | Store budget |\n"
                  "| --- | --- | --- | ---: | ---: |", file=stream)
            for monthly, _ in store_rows:
                for key, period, status, days, budget in monthly:
                    print(f"| {_comparison_markdown(key)} | {period} | {status} | {days} | {budget:,} |", file=stream)
            print("\n## Annual target check\n", file=stream)
            print("| Store ID | Annual target | Store budget | Difference |\n"
                  "| --- | ---: | ---: | ---: |", file=stream)
            for _, (key, target, actual) in store_rows:
                print(f"| {_comparison_markdown(key)} | {target:,} | {actual:,} | {actual - target:,} |", file=stream)
        overwritten = output.exists() or output.is_symlink()
        pending.replace(output)
    return overwritten


def _revise_location_budget(sales_csv, plan, closed_csv, targets_csv, output, details):
    inputs = sales_csv, plan, closed_csv, targets_csv
    annual_output = _annual_budget_path(output) if output.suffix.lower() == ".csv" else None
    outputs = (output, annual_output) if annual_output is not None else (output,)
    try:
        source_paths = {path.resolve() for path in inputs}
        for path in outputs:
            if path.resolve() in source_paths:
                raise ValueError(f"{path}: output would replace an input file. Choose a different --output path.")
            if path.is_dir():
                raise ValueError(f"{path}: output path is a directory. Choose a different --output path.")
        history_year, stores = _read_location_sales(sales_csv)
        year, plans = _read_location_plan(plan, stores, revision=True)
        targets = _read_annual_targets(targets_csv, plans)
        closed = _read_closed_budgets(closed_csv, year, targets)
        snapshot = Path(__file__).resolve().parents[1] / "data"
        benchmarks = analyze(load_snapshot(snapshot).sales)
        store_rows = []
        for key in sorted(plans):
            series, _, planned_days = plans[key]
            sales, days_open = stores[key]
            target, target_cell = targets[key]
            locked = closed[key]
            remaining = target - sum(locked.values())
            unlocked_days = {month: 0 if month in locked else planned_days[month] for month in MONTHS}
            revised = dict.fromkeys(MONTHS, 0)
            if remaining:
                if not any(unlocked_days[m] and (sales[m] or not days_open[m]) for m in MONTHS):
                    raise ValueError(f"{targets_csv}: {target_cell}: store {key!r} has CAD {remaining:,} left "
                                     f"but no unlocked month with positive projected sales in {plan}. "
                                     "Check the closed budgets, signed-off target, and planned open days.")
                shares, _, _ = _daily_budget(benchmarks[series], sales, days_open, unlocked_days)
                revised = allocate_annual_budget(shares, remaining)
            revised.update(locked)
            monthly = []
            for month in MONTHS:
                status = "Locked" if month in locked else "Revised"
                monthly.append((key, f"{year:04d}-{month:02d}", status, planned_days[month], revised[month]))
            store_rows.append((monthly, (key, target, sum(revised.values()))))
        count_locked = sum(len(months) for months in closed.values())
        locked_label = "budget" if count_locked == 1 else "budgets"
        count_stores = len(store_rows)
        check = "The store matches its annual target of" if count_stores == 1 else (
            f"All {count_stores} stores match annual targets totaling"
        )
        total = sum(target for target, _ in targets.values())
        summary = f"Kept {count_locked} closed store-month {locked_label}. {check} CAD {total:,}."
        if annual_output is None:
            replaced = _write_revision_markdown(output, year, history_year, inputs, store_rows, summary)
            overwritten = [output] if replaced else []
        else:
            overwritten = _write_location_budget(output, annual_output, store_rows, _REVISION_HEADERS, _REVISION_ANNUAL_HEADERS)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1

    print(summary)
    for path in outputs:
        print(f"Open {path}.", flush=True)
    if overwritten:
        print(f"Overwrote {', '.join(map(str, overwritten))}. Use --output to keep separate revisions.", file=sys.stderr)
    if details:
        print("Closed budgets stay fixed. Each unlocked month's historical sales per open day is weighted by "
              "its planned open days. Reopenings use scaled Ontario rates. After rounding down, remaining dollars "
              "go to the largest fractional amounts, with ties going to earlier months.", file=sys.stderr)
    return 0


def _check_revision_total(key, total, actual, target, actual_cell, target_cell):
    if total != actual or total != target:
        cell = actual_cell if total != actual else target_cell
        raise ValueError(f"{cell}: store {key!r} totals CAD {total:,} in its monthly rows. "
                         f"The annual check shows CAD {actual:,} against a target of CAD {target:,}. "
                         "Rebuild the revised budget from its signed-off targets.")


def _read_revision_annual(path, budgets):
    try:
        with _csv_input(path) as (records, header_line, header):
            location = _location_column(header, header_line)
            amount = _column(header, header_line, "Annual target (CAD)")
            store_amount = _column(header, header_line, "Store budget (CAD)")
            targets = {}
            for line, row in _sized_rows(records, header):
                key_cell = _cell(line, location, header[location])
                key = _location_key(row, location, key_cell)
                if key not in budgets:
                    raise ValueError(f"{key_cell}: store {key!r} is absent from the monthly budget. Use its matching annual check.")
                if key in targets:
                    raise ValueError(f"{key_cell}: duplicate annual check for store {key!r}. Keep one check per store.")
                actual_cell = _cell(line, store_amount, header[store_amount])
                target_cell = _cell(line, amount, header[amount])
                actual = _revision_dollars(row[store_amount].strip(), actual_cell)
                target = _revision_dollars(row[amount].strip(), target_cell)
                _check_revision_total(key, sum(budgets[key].values()), actual, target, actual_cell, target_cell)
                targets[key] = target
            if budgets.keys() - targets.keys():
                id_header = _cell(header_line, location, header[location])
                missing = ", ".join(repr(key) for key in sorted(budgets.keys() - targets.keys()))
                raise ValueError(f"{id_header}: missing annual checks for {missing}. Rebuild the revised budget.")
    except FileNotFoundError as error:
        raise ValueError(f"{path}: missing annual check file. Keep it beside the monthly CSV or rebuild the revised budget.") from error
    return targets


_CALENDAR_TARGET_REFERENCE = "the monthly plan total recovered from the recorded changes"


def _read_comparison_budget(path, year, original_stores=None, *, days_month=None, require_days=False):
    with _csv_input(path) as (records, header_line, header):
        location = _location_column(header, header_line)
        period = _column(header, header_line, "Budget month")
        store_amount = _column(header, header_line, "Store budget (CAD)")
        ontario_amount = _column(header, header_line, "Ontario budget (CAD)", required=False)
        monthly_amounts = [store_amount]
        annual_amount = None
        annual_path = None
        calendar_change = None
        target_basis = "ontario"
        if ontario_amount is not None:
            monthly_amounts.append(ontario_amount)
        else:
            annual_amount = _column(header, header_line, "Annual target (CAD)", required=False)
            status = _column(header, header_line, "Status", required=annual_amount is not None)
            if status is not None:
                target_basis = "revised"
                if annual_amount is None:
                    annual_path = _annual_budget_path(path)
            elif _column(header, header_line, "Calendar basis", required=False) is not None:
                calendar_change = _column(header, header_line, "Change from monthly plan (CAD)")
                target_basis = "calendar"
            else:
                _column(header, header_line, "Ontario budget (CAD)")
        days_column = _column(header, header_line, "Planned open days", required=require_days) if days_month else None
        budgets = {}
        targets = {}
        annual_checks = {}
        days = {}
        unnamed_value_fix = (
            "Leave unnamed columns empty. Use whole numbers for planned open days." if require_days else None
        )
        for line, row in _sized_rows(records, header, unnamed_value_fix=unnamed_value_fix):
            key_cell = _cell(line, location, header[location])
            key = _location_key(row, location, key_cell)
            if original_stores is not None and key not in original_stores:
                raise ValueError(f"{key_cell}: store {key!r} is absent from the original budget. Use the same stores.")
            month_cell = _cell(line, period, header[period])
            if annual_amount is not None and row[status].strip().casefold() == "annual check":
                if row[period].strip() != f"{year:04d}":
                    raise ValueError(f"{month_cell}: use {year:04d} for the annual check. Match the year in --budget-month.")
                if key in annual_checks:
                    raise ValueError(f"{key_cell}: duplicate annual check for store {key!r}. Keep one check per store.")
                actual_cell = _cell(line, store_amount, header[store_amount])
                target_cell = _cell(line, annual_amount, header[annual_amount])
                actual = _revision_dollars(row[store_amount].strip(), actual_cell)
                annual_checks[key] = actual, actual_cell, target_cell
                targets[key] = _revision_dollars(row[annual_amount].strip(), target_cell)
                continue
            budget_date = _location_date(row[period], month_cell, monthly=True)
            if budget_date.year != year:
                raise ValueError(f"{month_cell}: expected budget year {year:04d}. Match the year in --budget-month.")
            by_month = budgets.setdefault(key, {})
            if budget_date.month in by_month:
                raise ValueError(f"{month_cell}: duplicate month for store {key!r}. Keep one row per store and month.")
            dollars = []
            for column in monthly_amounts:
                cell = _cell(line, column, header[column])
                value = row[column].strip()
                if not value:
                    raise ValueError(f"{cell}: missing budget. Enter a whole CAD dollar amount, or 0 if closed.")
                cents = _read_amount(value, cell)
                if cents % 100:
                    raise ValueError(f"{cell}: enter a budget in whole CAD dollars.")
                dollars.append(cents // 100)
            by_month[budget_date.month] = dollars[0]
            if ontario_amount is not None:
                targets[key] = targets.get(key, 0) + dollars[1]
            elif calendar_change is not None:
                change_cell = _cell(line, calendar_change, header[calendar_change])
                change = _revision_dollars(row[calendar_change].strip(), change_cell, signed=True)
                monthly_plan = dollars[0] - change
                if monthly_plan < 0:
                    raise ValueError(f"{change_cell}: change exceeds the store budget. Rebuild the dated budget.")
                targets[key] = targets.get(key, 0) + monthly_plan
            if days_column is not None and budget_date.month == days_month:
                count = row[days_column].strip()
                if require_days:
                    count = _read_days(count, _cell(line, days_column, header[days_column]), year, days_month)
                days[key] = count

        id_header = _cell(header_line, location, header[location])
        period_header = _cell(header_line, period, header[period])
        if not budgets:
            raise ValueError(f"{period_header}: no budget rows. Use a monthly location-budget CSV.")
        if original_stores is not None and original_stores.keys() - budgets.keys():
            missing = ", ".join(repr(key) for key in sorted(original_stores.keys() - budgets.keys()))
            raise ValueError(f"{id_header}: missing stores {missing}. Use the same stores in both budgets.")
        if annual_checks.keys() - budgets.keys():
            key = min(annual_checks.keys() - budgets.keys())
            raise ValueError(f"{period_header}: no monthly rows for store {key!r}. Use all 12 months for each store.")
        for key, by_month in budgets.items():
            _require_location_months(by_month, year, key, period_header, "Use all 12 months for each store.")
            if annual_path is not None:
                continue
            total = sum(by_month.values())
            if annual_amount is not None:
                if key not in annual_checks:
                    raise ValueError(f"{id_header}: missing annual check for store {key!r}. Rebuild the revised budget.")
                actual, actual_cell, target_cell = annual_checks[key]
                _check_revision_total(key, total, actual, targets[key], actual_cell, target_cell)
                continue
            if total != targets[key]:
                if calendar_change is not None:
                    cell = _cell(header_line, calendar_change, header[calendar_change])
                    raise ValueError(
                        f"{cell}: store {key!r} totals CAD {total:,} but its monthly plan totals CAD {targets[key]:,}. "
                        "Rebuild the dated budget."
                    )
                cell = _cell(header_line, store_amount, header[store_amount])
                raise ValueError(
                    f"{cell}: store {key!r} totals CAD {total:,} but its Ontario budget totals CAD {targets[key]:,}. "
                    "Rebuild the monthly budget from its opening plan."
                )
    if annual_path is not None:
        targets = _read_revision_annual(annual_path, budgets)
    return budgets, targets, days, target_basis, annual_path


def _comparison_markdown(value):
    return re.sub(r"([\\`*_\[\]|])", r"\\\1", escape(value).replace("\r", "&#13;").replace("\n", "&#10;"))


def _comparison_source_names(original, adjusted):
    for depth in range(1, max(len(original.parts), len(adjusted.parts)) + 1):
        original_name = Path(*original.parts[-depth:]).as_posix()
        adjusted_name = Path(*adjusted.parts[-depth:]).as_posix()
        if original_name != adjusted_name:
            return original_name, adjusted_name
    return original.name, adjusted.name


def _write_comparison(output, source_names, month, selected, group, other_months, annual, target_bases, annual_sources,
                      *, include_open_days):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".budget-comparison-", dir=output.parent) as scratch:
        pending = Path(scratch) / output.name
        if output.suffix.lower() == ".csv":
            with pending.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                columns = ("Period", "Store ID", *_COMPARISON_AMOUNTS)
                if include_open_days:
                    columns += ("Original planned open days", "Adjusted planned open days")
                writer.writerow(columns)
                for key, before, after, before_days, after_days in selected:
                    row = (month, key, before, after, after - before)
                    if include_open_days:
                        row += (before_days, after_days)
                    writer.writerow(row)
        else:
            with pending.open("w", encoding="utf-8", newline="\n") as stream:
                original_name, adjusted_name = map(_comparison_markdown, source_names)
                print(f"# Budget comparison for {month}\n", file=stream)
                print(f"Original file is {original_name}. Adjusted file is {adjusted_name}. "
                      "Amounts are in whole Canadian dollars. Change is adjusted minus original.", file=stream)
                if annual_sources:
                    annual_files = ", ".join(map(_comparison_markdown, annual_sources))
                    print(f"Separate annual checks are in {annual_files}.", file=stream)
                header = "| Store ID | Original | Adjusted | Change |"
                rule = "| --- | ---: | ---: | ---: |"
                show_days = any(before_days or after_days for _, _, _, before_days, after_days in selected)
                if show_days:
                    print("Matching planned open days appear once. Pairs show original → adjusted.", file=stream)
                    header += " Planned open days |"
                    rule += " ---: |"
                print("", header, rule, sep="\n", file=stream)
                for key, before, after, before_days, after_days in [*selected, ("", *group, "", "")]:
                    label = _comparison_markdown(key) if key else "**Group total**"
                    row = f"| {label} | {before:,} | {after:,} | {after - before:,} |"
                    if show_days:
                        if before_days == after_days:
                            days = _comparison_markdown(before_days)
                        else:
                            days = f"{_comparison_markdown(before_days or '—')} → {_comparison_markdown(after_days or '—')}"
                        row += f" {days} |"
                    print(row, file=stream)
                print("\n## Group changes in other months\n", file=stream)
                if other_months:
                    print("| Month | Original | Adjusted | Change |\n| --- | ---: | ---: | ---: |", file=stream)
                    for period, before, after in other_months:
                        print(f"| {period} | {before:,} | {after:,} | {after - before:,} |", file=stream)
                else:
                    print("The group budget stays the same in the other months.", file=stream)
                print(f"\n## {month[:4]} annual target check\n", file=stream)
                if "calendar" in target_bases:
                    print(f"Dated budgets use {_CALENDAR_TARGET_REFERENCE} as their annual check.\n", file=stream)
                elif annual_sources:
                    print("Each annual store total matches its target. Revisions use signed-off targets. "
                          "Regular budgets use their Ontario totals.\n", file=stream)
                else:
                    target_source = "recorded in its budget file" if "revised" in target_bases else "from its Ontario budget"
                    print(f"Each annual store total matches the target {target_source}.\n", file=stream)
                print("| Store ID | Original | Adjusted | Change | Annual check |\n"
                      "| --- | ---: | ---: | ---: | --- |", file=stream)
                for key, before, after, check in annual:
                    label = _comparison_markdown(key) if key else "**Group total**"
                    print(f"| {label} | {before:,} | {after:,} | {after - before:,} | {check} |", file=stream)
        overwritten = output.exists() or output.is_symlink()
        pending.replace(output)
    return overwritten


def _compare_location_budgets(original, adjusted, selected_date, output, details, *, include_open_days=False):
    try:
        if output.resolve() in (original.resolve(), adjusted.resolve()):
            raise ValueError(f"{output}: output would replace an input file. Choose a different --output path.")
        if output.is_dir():
            raise ValueError(f"{output}: output path is a directory. Choose a different --output path.")
        year, month = selected_date.year, selected_date.month
        month_label = f"{year:04d}-{month:02d}"
        days_month = month if include_open_days or output.suffix.lower() == ".md" else None
        before, original_targets, original_days, original_basis, original_annual = _read_comparison_budget(
            original, year, days_month=days_month, require_days=include_open_days,
        )
        after, adjusted_targets, adjusted_days, adjusted_basis, adjusted_annual = _read_comparison_budget(
            adjusted, year, before, days_month=days_month, require_days=include_open_days,
        )
        annual_paths = original_annual, adjusted_annual
        if any(path is not None and output.resolve() == path.resolve() for path in annual_paths):
            raise ValueError(f"{output}: output would replace an input file. Choose a different --output path.")
        target_bases = {original_basis, adjusted_basis}
        group_months = {m: (sum(store[m] for store in before.values()), sum(store[m] for store in after.values()))
                        for m in MONTHS}
        selected = [(key, before[key][month], after[key][month], original_days.get(key, ""), adjusted_days.get(key, ""))
                    for key in sorted(before)]
        group = group_months[month]
        other_months = [(f"{year:04d}-{m:02d}", a, b) for m, (a, b) in group_months.items() if m != month and a != b]
        changed_targets = sum(original_targets[key] != adjusted_targets[key] for key in before)
        annual = [(key, original_targets[key], adjusted_targets[key],
                   "Target changed" if original_targets[key] != adjusted_targets[key] else "Target unchanged")
                  for key in sorted(before)]
        annual_before, annual_after = sum(original_targets.values()), sum(adjusted_targets.values())
        annual.append(("", annual_before, annual_after, "Store targets changed" if changed_targets else "Target unchanged"))
        source_names = _comparison_source_names(original, adjusted)
        annual_sources = [_annual_budget_path(Path(name)).as_posix()
                          for name, path in zip(source_names, annual_paths) if path is not None]
        overwritten = _write_comparison(
            output, source_names, month_label, selected, group, other_months, annual, target_bases, annual_sources,
            include_open_days=include_open_days,
        )
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1

    group_before, group_after = group
    change = group_after - group_before
    if change:
        direction = "rises" if change > 0 else "falls"
        print(f"The {month_label} group budget {direction} by CAD {abs(change):,}, "
              f"from CAD {group_before:,} to CAD {group_after:,}.")
    else:
        print(f"The {month_label} group budget stays at CAD {group_before:,}.")
    print(f"Open {output}.")
    if changed_targets:
        label = "store" if changed_targets == 1 else "stores"
        if annual_before == annual_after:
            group_target = f"The group target stays at CAD {annual_before:,}."
        else:
            group_target = f"The group target goes from CAD {annual_before:,} to CAD {annual_after:,}."
        print(f"Annual targets change for {changed_targets} {label}. {group_target}", flush=True)
    else:
        print(f"Annual targets stay the same and total CAD {annual_before:,}.", flush=True)
    if overwritten:
        print(f"Overwrote {output}. Use --output to keep separate comparisons.", file=sys.stderr)
    if details:
        if "calendar" in target_bases:
            print("Change is adjusted minus original. Dated budgets use "
                  f"{_CALENDAR_TARGET_REFERENCE} as their annual check.", file=sys.stderr)
        else:
            if annual_sources:
                target_source = "its signed-off target for a revision or its Ontario budget total for a regular plan"
            elif "revised" in target_bases:
                target_source = "the target recorded in the budget file"
            else:
                target_source = "the sum of its monthly Ontario budgets"
            print("Change is adjusted minus original. For each store and plan, the annual check compares "
                  f"the sum of its monthly store budgets with {target_source}.", file=sys.stderr)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sales_csv", type=Path, help="POS sales CSV or original location budget with --compare-with.")
    monthly_options = [
        parser.add_argument("--series", action="append", choices=SERIES,
                            help="Restaurant format. Required for monthly POS sales."),
        parser.add_argument("--annual-budget-cad", action="append", type=parse_annual_budget_cad,
                            help="Target in whole CAD dollars. Required for monthly POS sales."),
        parser.add_argument("--region", action="append", choices=REGIONS,
                            help="Benchmark for monthly POS sales (default: Ontario)."),
        parser.add_argument("--prior-year", action="append_const", const=True,
                            help="Use the latest complete benchmark year for monthly totals without opening days."),
        parser.add_argument("--month-column", action="append",
                            help="POS header for month labels such as YYYY-MM, Jan 2025, Jan-25, or 1/31/2025."),
        parser.add_argument("--sales-column", action="append", help="POS header for net sales before tax in CAD."),
        parser.add_argument("--days-open-column", action="append",
                            help="POS header for actual days open (default: days_open)."),
        parser.add_argument("--plan-year", action="append", type=int, metavar="YEAR",
                            help="Calendar year for budget months. Must match a separate --planned-days file."),
        parser.add_argument("--planned-days", action="append", type=Path, metavar="FILE",
                            help="Separate CSV with month and planned_days, one row per month in the plan year."),
    ]
    location_options = [
        parser.add_argument("--location-plan", action="append", type=Path, metavar="FILE",
                            help="CSV with monthly opening plans, targets and formats for daily POS sales."),
        parser.add_argument("--location-calendar", action="append", type=Path, metavar="FILE",
                            help="CSV with opening dates for selected store-months. Requires --location-plan."),
    ]
    closed_months_option = parser.add_argument(
        "--closed-months", action="append", type=Path, metavar="FILE",
        help="CSV with locked budgets by store and month. Requires --annual-targets and --location-plan.",
    )
    targets_option = parser.add_argument(
        "--annual-targets", action="append", type=Path, metavar="FILE",
        help="CSV with one signed-off annual target per store for --closed-months or --close-month.",
    )
    revision_options = [closed_months_option, targets_option]
    comparison_options = [
        parser.add_argument("--compare-with", action="append", type=Path, metavar="FILE",
                            help="Adjusted location budget, monthly revision, or dated budget CSV to compare."),
        parser.add_argument("--budget-month", action="append", metavar="YYYY-MM", help="Month to compare."),
    ]
    parser.add_argument("--include-open-days", action="store_true",
                        help="Add original and adjusted planned open days to a --compare-with CSV.")
    close_options = [
        parser.add_argument("--close-month", action="append", metavar="YYYY-MM",
                            help="Month to close from daily POS sales or monthly sales totals."),
        parser.add_argument("--store-roster", action="append", type=Path, metavar="FILE",
                            help="CSV with store IDs and names for --close-month."),
        parser.add_argument("--approved-budget", action="append", type=Path, metavar="FILE",
                            help="Approved monthly budget CSV for --close-month."),
        parser.add_argument("--revised-budget", action="append", type=Path, metavar="FILE",
                            help="Revised monthly budget CSV for --close-month."),
    ]
    output_option = parser.add_argument("--output", action="append", type=Path, metavar="FILE",
                                        help="Monthly CSV path for --location-plan. Use CSV or Markdown with "
                                             "--closed-months, --compare-with, --location-calendar or --close-month. "
                                             "Standard location budget CSVs have a separate annual check file ending in -annual.csv.")
    parser.add_argument("--details", action="store_true", help="Explain the budget basis on standard error.")
    args = parser.parse_args(argv)
    for option in monthly_options + location_options + revision_options + comparison_options + close_options + [output_option]:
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
        if option.dest not in ("month_column", "sales_column"):
            setattr(args, option.dest, values[-1])
    closing = any(getattr(args, option.dest) is not None for option in close_options)
    if args.include_open_days and (args.compare_with is None or closing):
        parser.error("--include-open-days requires a CSV comparison with --compare-with.")
    if closing:
        from .month_close import build_month_close

        for option in monthly_options + location_options + comparison_options + [closed_months_option]:
            if getattr(args, option.dest) is not None:
                parser.error(f"Remove {option.option_strings[0]} to build a month-close handoff.")
        missing = [option.option_strings[0] for option in [*close_options, targets_option]
                   if getattr(args, option.dest) is None]
        if missing:
            parser.error(f"A month-close handoff requires {', '.join(missing)}.")
        try:
            close_date = _location_date(args.close_month, "--close-month", monthly=True)
        except ValueError as error:
            parser.error(str(error))
        output = args.output or Path("output/month-close.csv")
        if output.suffix.lower() not in (".csv", ".md"):
            parser.error(f"{output}: use a .csv or .md file with --output for a month-close handoff.")
        return build_month_close(args.sales_csv, args.store_roster, args.approved_budget, args.revised_budget,
                                 args.annual_targets, close_date, output, args.details)
    if args.compare_with is not None:
        for option in monthly_options + location_options + revision_options:
            if getattr(args, option.dest) is not None:
                parser.error(f"Remove {option.option_strings[0]} with --compare-with. Use two monthly location budgets.")
        if args.budget_month is None:
            parser.error("--compare-with requires --budget-month YYYY-MM.")
        try:
            selected_date = _location_date(args.budget_month, "--budget-month", monthly=True)
        except ValueError as error:
            parser.error(str(error))
        output = args.output or Path("output/location-budget-comparison.csv")
        if output.suffix.lower() not in (".csv", ".md"):
            parser.error(f"{output}: use a .csv or .md file with --output for a comparison.")
        if args.include_open_days and output.suffix.lower() != ".csv":
            parser.error("--include-open-days requires a CSV output path.")
        return _compare_location_budgets(args.sales_csv, args.compare_with, selected_date, output, args.details,
                                         include_open_days=args.include_open_days)
    if args.budget_month is not None:
        parser.error("--budget-month requires --compare-with.")
    if args.location_calendar is not None and args.location_plan is None:
        parser.error("--location-calendar requires --location-plan.")
    if args.closed_months is not None or args.annual_targets is not None:
        if args.location_plan is None or args.closed_months is None or args.annual_targets is None:
            parser.error("Use --location-plan, --closed-months, and --annual-targets together to revise a budget.")
    if args.location_plan is not None:
        for option in monthly_options:
            if getattr(args, option.dest) is not None:
                parser.error(f"{option.option_strings[0]} is for monthly POS sales. Remove it with --location-plan.")
        if args.location_calendar is not None:
            from .location_calendar import build_calendar_budget

            output = args.output or Path("output/location-budget-calendar.csv")
            if output.suffix.lower() not in (".csv", ".md"):
                parser.error(f"{output}: use a .csv or .md file with --output for a dated opening plan.")
            return build_calendar_budget(args.sales_csv, args.location_plan, args.location_calendar, output,
                                         args.details, closed_csv=args.closed_months, targets_csv=args.annual_targets)
        if args.closed_months is not None:
            output = args.output or Path("output/location-budget-revision.csv")
            if output.suffix.lower() not in (".csv", ".md"):
                parser.error(f"{output}: use a .csv or .md file with --output for a budget revision.")
            return _revise_location_budget(
                args.sales_csv, args.location_plan, args.closed_months, args.annual_targets, output, args.details,
            )
        output = args.output or Path("output/location-budget.csv")
        if output.suffix.lower() != ".csv":
            parser.error(f"{output}: use a .csv file with --output.")
        return _build_location_budget(args.sales_csv, args.location_plan, output, args.details)
    if args.output is not None:
        parser.error("--output requires --location-plan or --compare-with. Redirect standard output to save a monthly POS budget.")
    missing = [flag for flag, value in (("--series", args.series), ("--annual-budget-cad", args.annual_budget_cad))
               if value is None]
    if missing:
        parser.error(f"the following arguments are required: {', '.join(missing)}")
    if args.annual_budget_cad < 0:
        parser.error("--annual-budget-cad must be nonnegative")
    if args.plan_year is not None and not 1 <= args.plan_year <= 9999:
        parser.error("--plan-year must be a calendar year from 1 to 9999")
    region = args.region or DEFAULT_REGION
    try:
        year, sales, days_open, planned_days, input_headers, adapted = _read_monthly_sales(
            args.sales_csv, args.month_column, args.sales_column,
            args.days_open_column, args.planned_days, args.plan_year,
        )
        if args.prior_year and days_open:
            parser.error("--prior-year requires monthly sales totals without opening days. "
                         "Remove --prior-year for a sales-per-open-day budget.")
        budget_year = args.plan_year
        if args.planned_days is not None:
            budget_year, planned_days = _read_planned_days(args.planned_days, sales, days_open, args.plan_year)
        elif planned_days:
            budget_year = args.plan_year or year + 1
        elif days_open:
            budget_year = args.plan_year or year
            planned_days = days_open

        snapshot = Path(__file__).resolve().parents[1] / "data"
        benchmark, years, retrieved_on = load_budget_benchmark(snapshot, args.series, region)
        source_year = years[-1] if args.prior_year else None
        if source_year is not None:
            year_label = str(source_year)
        elif len(years) > 1 and years[-1] - years[0] + 1 == len(years):
            year_label = f"{years[0]}–{years[-1]}"
        else:
            year_label = ", ".join(map(str, years))
        if args.details or adapted:
            month_header, sales_header = input_headers
            print(f"Used POS columns {month_header!r} and {sales_header!r}.", file=sys.stderr)
        if region != DEFAULT_REGION or source_year is not None:
            print(f"Used {region} sales from Statistics Canada ({year_label}), retrieved {retrieved_on}.",
                  file=sys.stderr)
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
                    f"{region} rates use calendar days. Both daily indexes use the store's historical open "
                    f"days as weights. Reopened months use {region} rates scaled to historical store sales. "
                    "Each budget weights its rates by the planned days.",
                    file=sys.stderr,
                )
            elif source_year is not None:
                print(f"Store shares use the input year's sales. {region} shares use {source_year} sales.",
                      file=sys.stderr)
            else:
                print(f"Store shares use the input year's sales. {region} shares use {year_label} monthly medians.",
                      file=sys.stderr)
        _write_budget(sys.stdout, year, sales, args.series, args.annual_budget_cad,
                      benchmark, budget_year, days_open, planned_days, region=region, source_year=source_year)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    zero_sales = [f"{year}-{month:02d}" for month in MONTHS if sales[month] == 0]
    if zero_sales and not days_open:
        budget_column = "Ontario budget" if region == DEFAULT_REGION else "benchmark_budget_cad"
        print(
            f"The store budget assigns CAD 0 to {', '.join(zero_sales)} because sales were zero. "
            f"If the store will be open in those months, review the {budget_column} column.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
