"""Join sales actuals and monthly budgets for a store handoff."""

import csv
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from .pos_budget import (
    _NET_SALES_HEADERS,
    _UNNAMED_SALES_VALUE_FIX,
    _cell,
    _column,
    _column_from,
    _comparison_markdown,
    _comparison_source_names,
    _csv_input,
    _header_name,
    _location_column,
    _location_date,
    _location_key,
    _read_amount,
    _read_annual_targets,
    _reporting_month,
    _revision_dollars,
    _sized_rows,
)


_AMOUNTS = (
    "Actual sales", "Approved budget", "Actual minus approved", "Next month approved", "Next month revised",
    "Sales year to date", "Budget left after close", "Sales needed for annual target",
)


def _read_roster(path):
    with _csv_input(path) as (records, head, header):
        store = _location_column(header, head)
        name = _column(header, head, "Store name")
        stores = {}
        for line, row in _sized_rows(records, header):
            cell = _cell(line, store, header[store])
            key = _location_key(row, store, cell)
            if key in stores:
                raise ValueError(f"{cell}: duplicate store {key!r}. Keep one roster row per store.")
            label = row[name].strip()
            if not label:
                raise ValueError(f"{_cell(line, name, header[name])}: missing store name. Enter the name from the roster.")
            stores[key] = label
        if not stores:
            raise ValueError(f"{_cell(head, store, header[store])}: no stores. Add a roster row for each store to report.")
    return stores


def _read_actuals(path, targets, close):
    with _csv_input(path) as (records, head, header):
        store = _column_from(header, head, "Store ID", "Location ID", "Location")
        date_column = _column_from(header, head, "Business Date", "Date", "Month", "Posting Period")
        monthly = _header_name(header[date_column]) in {"month", "posting_period"}
        amount = _column_from(header, head, *_NET_SALES_HEADERS)
        actuals = {key: {} for key in targets}
        seen = set()
        unnamed_value_fix = _UNNAMED_SALES_VALUE_FIX if monthly else None
        for line, row in _sized_rows(records, header, unnamed_value_fix=unnamed_value_fix):
            date_cell = _cell(line, date_column, header[date_column])
            if monthly:
                year, month, _ = _reporting_month(row[date_column].strip(), date_cell)
                period = date(year, month, 1)
            else:
                period = _location_date(row[date_column], date_cell)
            if period.year != close.year or period.month > close.month:
                continue
            id_cell = _cell(line, store, header[store])
            key = _location_key(row, store, id_cell)
            if key not in actuals:
                source = "sales export" if monthly else "POS export"
                raise ValueError(f"{id_cell}: store {key!r} has no annual target. Add its target or use the {source} for the target stores.")
            if (key, period) in seen:
                if monthly:
                    raise ValueError(f"{date_cell}: duplicate month {period:%Y-%m} for store {key!r}. "
                                     "Export one total per store and month.")
                raise ValueError(f"{date_cell}: duplicate date for store {key!r}. Export one daily total per store and date.")
            seen.add((key, period))
            amount_cell = _cell(line, amount, header[amount])
            cents = _read_amount(row[amount].strip(), amount_cell, signed=True)
            totals = actuals[key]
            totals[period.month] = totals.get(period.month, 0) + cents
        for key, totals in actuals.items():
            missing = [f"{close.year:04d}-{m:02d}" for m in range(1, close.month + 1) if m not in totals]
            if missing:
                cell = _cell(head, date_column, header[date_column])
                raise ValueError(f"{cell}: store {key!r} is missing actuals for {', '.join(missing)}. "
                                 "Export sales for each month through close. Include a zero row for a month without sales.")
    return actuals, monthly


def _read_budgets(path, targets, periods, close, *, revised=False):
    with _csv_input(path) as (records, head, header):
        store = _location_column(header, head)
        month = _column(header, head, "Budget month")
        amount = _column(header, head, "Store budget (CAD)")
        status = _column(header, head, "Status", required=False) if revised else None
        basis = _column(header, head, "Calendar basis", required=False) if revised and status is None else None
        lock_column, lock_value = (basis, "locked budget") if status is None else (status, "locked")
        budgets = {key: {} for key in targets}
        for line, row in _sized_rows(records, header):
            if status is not None and row[status].strip().casefold() == "annual check":
                continue
            month_cell = _cell(line, month, header[month])
            period = _location_date(row[month], month_cell, monthly=True).replace(day=1)
            if period not in periods:
                continue
            id_cell = _cell(line, store, header[store])
            key = _location_key(row, store, id_cell)
            if key not in budgets:
                raise ValueError(f"{id_cell}: store {key!r} has no annual target. Use the same stores in both budgets and targets.")
            if period in budgets[key]:
                raise ValueError(f"{month_cell}: duplicate month for store {key!r}. Keep one budget row per store and month.")
            if lock_column is not None and period <= close and row[lock_column].strip().casefold() != lock_value:
                status_cell = _cell(line, lock_column, header[lock_column])
                raise ValueError(f"{status_cell}: store {key!r} has an unlocked budget for {period:%Y-%m}. "
                                 f"Use a revision with all budgets through close marked {lock_value.title()}.")
            amount_cell = _cell(line, amount, header[amount])
            budgets[key][period] = _revision_dollars(row[amount].strip(), amount_cell)

        for key, by_month in budgets.items():
            missing = [f"{period:%Y-%m}" for period in sorted(periods - by_month.keys())]
            if missing:
                cell = _cell(head, month, header[month])
                raise ValueError(f"{cell}: store {key!r} is missing {'revised' if revised else 'approved'} budgets for "
                                 f"{', '.join(missing)}. Add one row per missing month.")
            if revised:
                total = sum(value for period, value in by_month.items() if period.year == close.year)
                target = targets[key][0]
                if total != target:
                    cell = _cell(head, amount, header[amount])
                    raise ValueError(f"{cell}: store {key!r} has CAD {total:,} in {close.year} revised budgets "
                                     f"against a CAD {target:,} annual target. Check the monthly revision and signed-off target.")
    return budgets


def _format_cents(cents, *, grouped=False):
    dollars, remainder = divmod(abs(cents), 100)
    whole = f"{dollars:,}" if grouped else str(dollars)
    sign = "-" if cents < 0 else ""
    return f"{sign}{whole}.{remainder:02d}"


def _write_handoff(output, inputs, close_label, following_label, rows, summary, *, monthly_actuals):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".month-close-", dir=output.parent) as scratch:
        pending = Path(scratch) / output.name
        if output.suffix.lower() == ".csv":
            with pending.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("Close month", "Store ID", "Store name", *(f"{name} (CAD)" for name in _AMOUNTS)))
                for key, name, amounts in rows:
                    writer.writerow((close_label, key, name, *map(_format_cents, amounts)))
        else:
            with pending.open("w", encoding="utf-8", newline="\n") as stream:
                print(f"# Month close for {close_label}\n\n{summary}\n", file=stream)
                print(f"Amounts are in Canadian dollars. Next month is {following_label}.", file=stream)
                sales, roster, approved, revised, targets = inputs
                approved_name, revised_name = _comparison_source_names(approved, revised)
                actuals_label = "Monthly actuals" if monthly_actuals else "POS actuals"
                sources = ((actuals_label, sales.name), ("Store roster", roster.name), ("Approved budget", approved_name),
                           ("Revised budget", revised_name), ("Annual targets", targets.name))
                for role, name in sources:
                    print(f"- {role} from {_comparison_markdown(name)}", file=stream)
                print("\n| Store ID | Store name | " + " | ".join(_AMOUNTS) + " |", file=stream)
                print("| --- | --- |" + " ---: |" * len(_AMOUNTS), file=stream)
                for key, name, amounts in rows:
                    money = " | ".join(_format_cents(amount, grouped=True) for amount in amounts)
                    print(f"| {_comparison_markdown(key)} | {_comparison_markdown(name)} | {money} |", file=stream)
        overwritten = output.exists() or output.is_symlink()
        pending.replace(output)
    return overwritten


def build_month_close(sales_csv, roster_csv, approved_csv, revised_csv, targets_csv, close, output, details):
    inputs = sales_csv, roster_csv, approved_csv, revised_csv, targets_csv
    close = close.replace(day=1)
    close_label = close.isoformat()[:7]
    try:
        if output.resolve() in {path.resolve() for path in inputs}:
            raise ValueError(f"{output}: output would replace an input file. Choose a different --output path.")
        if output.is_dir():
            raise ValueError(f"{output}: output path is a directory. Choose a different --output path.")
        if close.month == 12 and close.year == 9999:
            raise ValueError("--close-month: next January is outside the supported date range. Use an earlier month.")
        following = date(close.year + (close.month == 12), close.month % 12 + 1, 1)
        stores = _read_roster(roster_csv)
        targets = _read_annual_targets(targets_csv, stores, require_all=False)
        actuals, monthly_actuals = _read_actuals(sales_csv, targets, close)
        approved = _read_budgets(approved_csv, targets, {close, following}, close)
        revised_periods = {date(close.year, month, 1) for month in range(1, 13)} | {following}
        revised = _read_budgets(revised_csv, targets, revised_periods, close, revised=True)
        rows = []
        for key, (target, _) in sorted(targets.items()):
            actual = actuals[key][close.month]
            plan = approved[key][close] * 100
            ytd = sum(actuals[key].values())
            frozen = sum(amount for period, amount in revised[key].items() if period <= close)
            rows.append((key, stores[key], (
                actual, plan, actual - plan, approved[key][following] * 100, revised[key][following] * 100,
                ytd, (target - frozen) * 100, target * 100 - ytd,
            )))
        group_variance = sum(amounts[2] for _, _, amounts in rows)
        if group_variance:
            direction = "above" if group_variance > 0 else "below"
            difference = f"CAD {_format_cents(abs(group_variance), grouped=True)} {direction} the approved budget"
        else:
            difference = "equal to the approved budget"
        summary = f"The {close_label} group sales were {difference}."
        overwritten = _write_handoff(
            output, inputs, close_label, following.isoformat()[:7], rows, summary, monthly_actuals=monthly_actuals,
        )
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1

    print(summary)
    print(f"Open {output}.", flush=True)
    if overwritten:
        print(f"Overwrote {output}. Use --output to keep separate month-close handoffs.", file=sys.stderr)
    if details:
        print("Budget left after close is the annual target less frozen revised budgets. "
              "Sales needed for annual target is the annual target less year-to-date actual sales.", file=sys.stderr)
    return 0
