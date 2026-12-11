"""Budget stores using dated opening plans."""

import csv
import re
import sys
from calendar import monthrange
from collections import defaultdict
from fractions import Fraction
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from .analysis import MONTHS, analyze
from .budget import allocate_annual_budget
from .data import load_snapshot
from .pos_budget import (
    _cell, _check_unnamed_values, _column_from, _comparison_markdown, _csv_input, _daily_budget_rates,
    _location_date, _location_key, _read_annual_targets, _read_closed_budgets,
    _read_location_plan, _read_location_sales, _shares, _sized_rows,
)


_LOCKED_BUDGET_BASIS = "Locked budget"
_CALENDAR_TIMESTAMP = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})T(.*)")


def _read_opening_calendar(path, year, stores):
    with _csv_input(path) as (records, header_line, header):
        location = _column_from(header, header_line, "Store ID", "Location", "Location ID")
        day = _column_from(header, header_line, "Date", "Business Date")
        status = _column_from(header, header_line, "Open/Closed", "Trading Day", "Status")
        unnamed = [column for column, field in enumerate(header) if not field]
        calendar = {key: {} for key in stores}
        for line, row in _sized_rows(records, header):
            id_cell = _cell(line, location, header[location])
            key = _location_key(row, location, id_cell)
            if key not in stores:
                raise ValueError(f"{id_cell}: unknown store {key!r}. Match a store ID in the monthly opening plan.")
            date_cell = _cell(line, day, header[day])
            value = row[day].strip()
            timestamp = _CALENDAR_TIMESTAMP.fullmatch(value)
            if timestamp:
                if not re.fullmatch(r"00:00:00(?:\.0+)?", timestamp[2]):
                    raise ValueError(f"{date_cell}: enter a date or a midnight timestamp without a time zone.")
                _check_unnamed_values(line, row, unnamed, "Leave unnamed columns empty and check the opening status.")
                value = timestamp[1]
            planned_date = _location_date(value, date_cell)
            if planned_date.year != year:
                raise ValueError(f"{date_cell}: expected {year:04d}. Match the year in the monthly opening plan.")
            schedule = calendar[key].setdefault(planned_date.month, {})
            if planned_date in schedule:
                raise ValueError(f"{date_cell}: duplicate date for store {key!r}. Keep one row per store and date.")
            state = row[status].strip().casefold()
            if state not in ("open", "closed", "1", "0"):
                status_cell = _cell(line, status, header[status])
                raise ValueError(f"{status_cell}: enter Open, Closed, 1, or 0.")
            schedule[planned_date] = state in ("open", "1")

        date_header = _cell(header_line, day, header[day])
        if not any(calendar.values()):
            raise ValueError(f"{date_header}: no calendar rows. Add every date for at least one store and month.")
        for key, by_month in calendar.items():
            for month, schedule in by_month.items():
                last_day = monthrange(year, month)[1]
                if len(schedule) != last_day:
                    missing = set(range(1, last_day + 1)) - {day.day for day in schedule}
                    period = f"{year:04d}-{month:02d}"
                    raise ValueError(
                        f"{date_header}: store {key!r} is missing days {_day_ranges(missing)} in {period}. "
                        "Add one row per date, including closed dates."
                    )
    return calendar


def _day_ranges(days):
    ranges = []
    for _, group in groupby(enumerate(sorted(days)), key=lambda pair: pair[1] - pair[0]):
        consecutive = [day for _, day in group]
        first, last = consecutive[0], consecutive[-1]
        ranges.append(str(first) if first == last else f"{first}-{last}")
    return ", ".join(ranges)


def _dated_projection(month, schedule, store_rates, budget_rates, weekday_rates):
    open_dates = [day for day, is_open in schedule.items() if is_open]
    closed_dates = [day.day for day, is_open in schedule.items() if not is_open]
    projected = Fraction(0)
    if not open_dates:
        basis = "Closed on dated plan"
    elif month not in store_rates:
        projected = budget_rates[month] * len(open_dates)
        basis = "Ontario rate for reopening"
    else:
        rates = [weekday_rates.get((month, day.weekday())) for day in open_dates]
        matched = sum(rate is not None for rate in rates)
        projected = sum(budget_rates[month] if rate is None else rate for rate in rates)
        basis = f"Weekday rates for {matched} of {len(open_dates)} open days"
        if matched < len(open_dates):
            basis += f", month average for {len(open_dates) - matched}"
    if closed_dates and open_dates:
        basis += f". Closed on days {_day_ranges(closed_dates)}"
    return projected, len(open_dates), basis


def _budget_rows(key, year, plan, store_history, weekday_rates, calendar, target, locked, benchmark, source_paths):
    _, _, monthly_days = plan
    sales, historical_days = store_history
    _, store_rates, budget_rates, _, _ = _daily_budget_rates(benchmark, sales, historical_days)
    baseline_weights = {month: budget_rates[month] * monthly_days[month] for month in MONTHS if month not in locked}
    dated_weights = baseline_weights.copy()
    days = monthly_days.copy()
    basis = {
        month: (_LOCKED_BUDGET_BASIS if month in locked else
                "Closed on monthly plan" if not days[month] else
                "Ontario rate for reopening" if month not in store_rates else "Monthly opening plan")
        for month in MONTHS
    }
    for month, schedule in calendar.items():
        if month not in locked:
            dated_weights[month], days[month], basis[month] = _dated_projection(
                month, schedule, store_rates, budget_rates, weekday_rates,
            )

    remaining = target - sum(locked.values())
    baseline = dict.fromkeys(MONTHS, 0)
    dated = dict.fromkeys(MONTHS, 0)
    if remaining:
        for path, weights, budget in zip(source_paths, (baseline_weights, dated_weights), (baseline, dated)):
            if not any(weights.values()):
                raise ValueError(
                    f"{path}: store {key!r} has CAD {remaining:,} left but no unlocked month with "
                    "positive projected sales. Check open dates, sales, and locked amounts."
                )
            budget.update(allocate_annual_budget(_shares(weights), remaining))
    baseline.update(locked)
    dated.update(locked)
    return [
        (key, f"{year:04d}-{month:02d}", days[month], dated[month], dated[month] - baseline[month], basis[month])
        for month in MONTHS
    ]


def _write_calendar_budget(output, year, history_year, inputs, summary, rows):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".location-calendar-", dir=output.parent) as scratch:
        pending = Path(scratch) / output.name
        if output.suffix.lower() == ".csv":
            with pending.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("Store ID", "Budget month", "Planned open days", "Store budget (CAD)",
                                 "Change from monthly plan (CAD)", "Calendar basis"))
                writer.writerows(rows)
        else:
            with pending.open("w", encoding="utf-8", newline="\n") as stream:
                pos, plan, calendar, *revision = (_comparison_markdown(path.name) for path in inputs)
                print(f"# Budgets by opening date for {year:04d}\n", file=stream)
                print(f"{summary}\n", file=stream)
                print(f"POS history for {history_year:04d} is {pos}. The monthly plan is {plan}. "
                      f"The dated plan is {calendar}.", file=stream)
                if revision:
                    print(f"Locked amounts are from {revision[0]}. Annual targets are from {revision[1]}.", file=stream)
                print("Amounts are in whole Canadian dollars. Change compares both plans using the same targets "
                      "and locked amounts.", file=stream)
                print(_METHOD, file=stream)
                print("\n| Store ID | Month | Open days | Store budget | Change from monthly plan | Calendar basis |\n"
                      "| --- | --- | ---: | ---: | ---: | --- |", file=stream)
                for key, period, days, budget, change, basis in rows:
                    print(f"| {_comparison_markdown(key)} | {period} | {days} | {budget:,} | {change:,} | {basis} |",
                          file=stream)
        overwritten = output.exists() or output.is_symlink()
        pending.replace(output)
    return overwritten


_METHOD = (
    "Dated openings use historical sales per open day for the matching store, month, and weekday. "
    "Missing weekdays use the store's monthly average. Reopenings use a scaled 2022–2025 Ontario rate."
)


def build_calendar_budget(sales_csv, plan, calendar_path, output, details, *, closed_csv=None, targets_csv=None):
    inputs = (sales_csv, plan, calendar_path)
    if closed_csv is not None:
        inputs += (closed_csv, targets_csv)
    history = defaultdict(lambda: defaultdict(lambda: [0, 0]))

    def add_open_day(key, business_date, cents):
        totals = history[key][business_date.month, business_date.weekday()]
        totals[0] += cents
        totals[1] += 1

    try:
        if output.resolve() in {path.resolve() for path in inputs}:
            raise ValueError(f"{output}: output would replace an input file. Choose a different --output path.")
        if output.is_dir():
            raise ValueError(f"{output}: output path is a directory. Choose a different --output path.")
        history_year, stores = _read_location_sales(sales_csv, on_day=add_open_day)
        year, plans = _read_location_plan(plan, stores, revision=closed_csv is not None)
        calendar = _read_opening_calendar(calendar_path, year, plans)
        if closed_csv is None:
            targets = {key: target for key, (_, target, _) in plans.items()}
            closed = {key: {} for key in plans}
        else:
            target_rows = _read_annual_targets(targets_csv, plans)
            closed = _read_closed_budgets(closed_csv, year, target_rows)
            targets = {key: amount for key, (amount, _) in target_rows.items()}
        snapshot = Path(__file__).resolve().parents[1] / "data"
        benchmarks = analyze(load_snapshot(snapshot).sales)
        rows = []
        for key in sorted(plans):
            rates = {weekday: Fraction(cents, 100 * days) for weekday, (cents, days) in history[key].items()}
            rows.extend(_budget_rows(key, year, plans[key], stores[key], rates, calendar[key], targets[key], closed[key],
                                     benchmarks[plans[key][0]], (plan, calendar_path)))
        changed = sum(change != 0 for _, _, _, _, change, _ in rows)
        label = "budget" if changed == 1 else "budgets"
        check = "The store matches its annual target of" if len(plans) == 1 else (
            f"All {len(plans)} stores match annual targets totaling"
        )
        summary = f"Dated plans changed {changed} store-month {label}. {check} CAD {sum(targets.values()):,}."
        overwritten = _write_calendar_budget(output, year, history_year, inputs, summary, rows)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1

    print(summary)
    print(f"Open {output}.", flush=True)
    for key, period, days, budget, _, basis in rows:
        if days and budget == 0 and basis != _LOCKED_BUDGET_BASIS:
            print(
                f"{output}: store {key!r} is scheduled to open in {period} but has a budget of CAD 0. "
                "Check historical sales, planned open days, and the annual target.",
                file=sys.stderr,
            )
    if overwritten:
        print(f"Overwrote {output}. Use --output to keep separate budgets.", file=sys.stderr)
    if details:
        print(_METHOD, file=sys.stderr)
    return 0
