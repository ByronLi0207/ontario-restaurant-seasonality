import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def _write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(rows)


def _read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream))


def _run(tmp_path, *args, stdio_encoding="utf-8"):
    return subprocess.run(
        [sys.executable, "-S", "-m", "data_report.pos_budget", *args],
        cwd=tmp_path,
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING=stdio_encoding,
                 LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0"),
        capture_output=True, encoding="utf-8", timeout=15,
    )


def _calendar_rows(open_days):
    return [
        [" LOCation   ID ", " DATE ", "Open/Closed"], [],
        *[["0017", f"2/{day}/2027" if day < 10 else f"2027/02/{day}", " Open " if day in open_days else "0"]
          for day in range(1, 29)],
    ]


@pytest.fixture
def inputs(tmp_path):
    history = [
        ["location id", " date ", " NET   SALES ", "Net Orders"], [],
        ["0017", "2025-01-06", "1,000.00", 26],
        ["0017", "2025-02-07", "2,500.00", 61],
        ["0017", "2025-02-08", "1,500.00", 47],
        ["0017", "2025-02-09", "500.00", 17],
        *[["0017", f"2025-{month:02d}-01", "1,000.00", 21] for month in range(3, 13)],
    ]
    _write_csv(tmp_path / "daily.csv", history)
    _write_csv(tmp_path / "plan.csv", [
        ["Store ID", "Budget Month", "Planned Open Days", "Annual Target (CAD)", "Restaurant Format"],
        *[["0017", f"2027-{month:02d}", (2 if month <= 2 else 0), "10,000", "Full service"]
          for month in range(1, 13)],
    ])
    calendar = tmp_path / "dates.csv"
    _write_csv(calendar, _calendar_rows({5, 6}))
    return "daily.csv", "--location-plan", "plan.csv", "--location-calendar", calendar.name


@pytest.mark.parametrize(("open_days", "budgets", "changes", "basis"), [
    ({5, 6}, (3333, 6667), (-667, 667), "Weekday rates for 2 of 2 open days. Closed on days 1-4, 7-28"),
    ({6, 7}, (5000, 5000), (1000, -1000), "Weekday rates for 2 of 2 open days. Closed on days 1-5, 8-28"),
    ({1, 5}, (3333, 6667), (-667, 667), "Weekday rates for 1 of 2 open days, month average for 1. Closed on days 2-4, 6-28"),
    (set(), (10000, 0), (6000, -6000), "Closed on dated plan"),
])
def test_dated_openings_match_hand_calculated_budgets(tmp_path, inputs, open_days, budgets, changes, basis):
    _write_csv(tmp_path / "dates.csv", _calendar_rows(open_days))
    result = _run(tmp_path, *inputs)

    assert result.returncode == 0, result.stderr
    assert result.stdout.replace("\\", "/").splitlines() == [
        "Dated plans changed 2 store-month budgets. The store matches its annual target of CAD 10,000.",
        "Open output/location-budget-calendar.csv.",
    ]
    assert result.stderr == ""
    output = tmp_path / "output/location-budget-calendar.csv"
    assert list(output.parent.iterdir()) == [output]
    assert output.read_bytes().startswith(b"\xef\xbb\xbf")
    header, *rows = _read_csv(output)
    assert header == ["Store ID", "Budget month", "Planned open days", "Store budget (CAD)",
                      "Change from monthly plan (CAD)", "Calendar basis"]
    # Pooled February rate is CAD 1,500. Baseline weights 2,000:3,000 allocate 4,000:6,000.
    # Feb 5, 6 and 7 in 2027 are Fri, Sat and Sun. The two weekend schedules use
    # February weights 2,500 + 1,500 or 1,500 + 500. The missing Monday uses 1,500.
    jan, feb = budgets
    jan_change, feb_change = changes
    assert rows[:2] == [
        ["0017", "2027-01", "2", str(jan), str(jan_change), "Monthly opening plan"],
        ["0017", "2027-02", str(len(open_days)), str(feb), str(feb_change), basis],
    ]
    assert len(rows) == 12
    assert sum(int(row[3]) for row in rows) == 10000
    assert sum(int(row[4]) for row in rows) == 0


def test_dated_openings_accept_ledger_status_as_a_fallback(tmp_path, inputs):
    calendar = tmp_path / "dates.csv"
    rows = _calendar_rows({5, 6})
    rows[0][2] = "Status"
    _write_csv(calendar, rows)
    result = _run(tmp_path, *inputs, "--output", "ledger-budget.csv")

    assert result.returncode == 0, result.stderr
    expected = (tmp_path / "ledger-budget.csv").read_bytes()
    assert _read_csv(tmp_path / "ledger-budget.csv")[2][:5] == ["0017", "2027-02", "2", "6667", "667"]

    rows[0].append("Open/Closed")
    for row in rows[2:]:
        state = row[2]
        row[2] = "0" if state.strip() == "Open" else "Open"
        row.append(state)
    _write_csv(calendar, rows)
    result = _run(tmp_path, *inputs, "--output", "canonical-budget.csv")

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "canonical-budget.csv").read_bytes() == expected


def test_dated_openings_accept_midnight_timestamp_export(tmp_path, inputs):
    _write_csv(tmp_path / "dates.csv", [
        ["Location ID", "Date", "Status"],
        *[["0017", f"2027-02-{day:02d}T00:00:00.000", "Open" if day in (5, 6) else "Closed"]
          for day in range(1, 29)],
    ])

    result = _run(tmp_path, *inputs)

    assert result.returncode == 0, result.stderr
    assert _read_csv(tmp_path / "output/location-budget-calendar.csv")[2][:5] == [
        "0017", "2027-02", "2", "6667", "667",
    ]


def test_dated_midnight_export_prefers_exact_date_and_status_columns(tmp_path, inputs):
    rows = [["Store ID", "Date", "Open/Closed", "Business Date", "Status", "Notes"]]
    for day in range(1, 29):
        status = "Open" if day in (5, 6) else "Closed"
        rows.append(["0017", f"2027-02-{day:02d}T00:00:00", status, "", "Open", "Caf\u00e9"])
    _write_csv(tmp_path / "dates.csv", rows)

    result = _run(tmp_path, *inputs)

    assert result.returncode == 0, result.stderr
    assert _read_csv(tmp_path / "output/location-budget-calendar.csv")[2][:5] == [
        "0017", "2027-02", "2", "6667", "667",
    ]


@pytest.mark.parametrize(("raw_date", "expected"), [
    ("2027-02-01T00:00:00.001", "midnight timestamp without a time zone"),
    ("2027-02-01T00:00:00-05:00", "midnight timestamp without a time zone"),
    ("2027-02-29T00:00:00", "invalid date"),
    ("", "invalid date"),
    ("2027-02-01T00:00:00", "missing days 2-28"),
])
def test_dated_midnight_export_rejects_ambiguous_dates_and_short_schedules(tmp_path, inputs, raw_date, expected):
    _write_csv(tmp_path / "dates.csv", [["Store ID", "Date", "Open/Closed"], ["0017", raw_date, "Open"]])
    output = tmp_path / "keep.csv"
    output.write_bytes(b"previous report")

    result = _run(tmp_path, *inputs, "--output", output.name)

    assert result.returncode == 1
    assert result.stdout == ""
    assert expected in result.stderr
    assert output.read_bytes() == b"previous report"


def test_dated_midnight_export_checks_duplicates_after_normalizing_dates(tmp_path, inputs):
    rows = _calendar_rows({5, 6})
    rows.append(["0017", "2027-02-01T00:00:00.000", "Open"])
    _write_csv(tmp_path / "dates.csv", rows)

    result = _run(tmp_path, *inputs)

    assert result.returncode == 1
    assert "duplicate date" in result.stderr
    assert not (tmp_path / "output").exists()


def test_dated_midnight_export_rejects_unquoted_decimal_status(tmp_path, inputs):
    rows = ["Store ID,Date,Open/Closed,", "0017,2027-02-01T00:00:00.000,1,0"]
    rows.extend(f"0017,2027-02-{day:02d}T00:00:00.000,Closed" for day in range(2, 29))
    (tmp_path / "dates.csv").write_bytes(("\ufeff" + "\r\n".join(rows) + "\r\n").encode("utf-8"))
    output = tmp_path / "keep.csv"
    output.write_bytes(b"previous report")

    result = _run(tmp_path, *inputs, "--output", output.name)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "line 2, column 4: value under an empty header" in result.stderr
    assert output.read_bytes() == b"previous report"


def test_comparison_accepts_dated_calendar_budgets(tmp_path, inputs):
    calendar = tmp_path / "dates.csv"
    for filename, open_days in (("last-week.csv", {5, 6}), ("this-week.csv", {6, 7})):
        _write_csv(calendar, _calendar_rows(open_days))
        result = _run(tmp_path, *inputs, "--output", filename)
        assert result.returncode == 0, result.stderr

    arguments = ("last-week.csv", "--compare-with", "this-week.csv", "--budget-month", "2027-02",
                 "--output", "approval.md", "--details")
    result = _run(tmp_path, *arguments)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "The 2027-02 group budget falls by CAD 1,667, from CAD 6,667 to CAD 5,000.",
        "Open approval.md.",
        "Annual targets stay the same and total CAD 10,000.",
    ]
    assert "monthly plan total recovered from the recorded changes" in result.stderr
    report = tmp_path / "approval.md"
    expected = report.read_text(encoding="utf-8")
    assert "| 0017 | 6,667 | 5,000 | -1,667 | 2 |" in expected
    assert "| 0017 | 10,000 | 10,000 | 0 | Target unchanged |" in expected

    updated = tmp_path / "this-week.csv"
    rows = _read_csv(updated)
    rows[2][4] = "-999"
    _write_csv(updated, rows)
    result = _run(tmp_path, *arguments)

    assert result.returncode == 1
    assert "its monthly plan totals CAD 9,999" in result.stderr
    assert report.read_text(encoding="utf-8") == expected


@pytest.mark.parametrize("stdio_encoding", ["utf-8", "cp1252"])
def test_dated_openings_keep_locked_budgets_and_write_one_markdown_file(tmp_path, inputs, stdio_encoding):
    plan = tmp_path / "plan.csv"
    rows = _read_csv(plan)
    rows[3][2] = 2  # Leave March open to receive a share of the remaining budget.
    _write_csv(plan, rows)
    dates = _read_csv(tmp_path / "dates.csv")
    dates += [["0017", f"2027-01-{day:02d}", "Closed"] for day in range(1, 32)]
    _write_csv(tmp_path / "dates.csv", dates)
    _write_csv(tmp_path / "closed.csv", [["Store ID", "Budget Month", "Closed Budget (CAD)"], ["0017", "2027-01", "1,250"]])
    _write_csv(tmp_path / "targets.csv", [["Store ID", "Annual Target (CAD)"], ["0017", "10,250"]])
    result = _run(tmp_path, *inputs, "--closed-months", "closed.csv", "--annual-targets", "targets.csv",
                  "--output", "handoff/review.md", "--details", stdio_encoding=stdio_encoding)

    assert result.returncode == 0, result.stderr
    assert result.stdout.replace("\\", "/").splitlines() == [
        "Dated plans changed 2 store-month budgets. The store matches its annual target of CAD 10,250.",
        "Open handoff/review.md.",
    ]
    assert "matching store, month, and weekday" in result.stderr
    assert "2022\u20132025" in result.stderr
    output = tmp_path / "handoff/review.md"
    assert list(output.parent.iterdir()) == [output]
    assert not (tmp_path / "output").exists()
    header, table = output.read_text(encoding="utf-8").split("| Store ID |", 1)
    assert "whole Canadian dollars" in header
    assert all(name in header for name in ("daily.csv", "plan.csv", "dates.csv", "closed.csv", "targets.csv"))
    # CAD 9,000 remains after January. February and March go from a 3:2
    # weight ratio (5,400:3,600) to 4:2 (6,000:3,000).
    assert "| 0017 | 2027-01 | 2 | 1,250 | 0 | Locked budget |" in table
    assert "| 0017 | 2027-02 | 2 | 6,000 | 600 | Weekday rates for 2 of 2 open days." in table
    assert "| 0017 | 2027-03 | 2 | 3,000 | -600 | Monthly opening plan |" in table


def test_dated_openings_use_the_same_ontario_rate_for_a_full_month_reopening(tmp_path, inputs):
    history = tmp_path / "daily.csv"
    header, _, *sales = _read_csv(history)
    _write_csv(history, [
        [*header, "Trading Day"],
        *[[key, date, amount, orders, "Open"] for key, date, amount, orders in sales if not date.startswith("2025-02")],
        ["0017", "2025-02-01", "0.00", "0", "Closed"],
    ])
    result = _run(tmp_path, *inputs)

    assert result.returncode == 0, result.stderr
    _, *rows = _read_csv(tmp_path / "output/location-budget-calendar.csv")
    assert rows[1][2] == "2"
    assert rows[1][4:] == ["0", "Ontario rate for reopening. Closed on days 1-4, 7-28"]
    assert all(row[4] == "0" for row in rows)


def test_dated_openings_require_a_history_flag_for_zero_sales(tmp_path, inputs):
    history = tmp_path / "daily.csv"
    header, _, *sales = _read_csv(history)
    sales = [row for row in sales if not row[1].startswith("2025-02")]
    zero_sales = ["0017", "2025-02-01", "0.00", "0"]
    _write_csv(history, [header, *sales, zero_sales])
    dates = _calendar_rows({5, 6})
    dates[2:] = [["0017", f"2027-03-{day:02d}", "Closed"] for day in range(1, 32)]
    _write_csv(tmp_path / "dates.csv", dates)

    result = _run(tmp_path, *inputs)

    assert result.returncode == 1
    assert f"daily.csv: line {len(sales) + 2}, column 3 ('NET   SALES')" in result.stderr
    assert "Add a Trading Day or Open/Closed column" in result.stderr
    assert "Open or Closed (1 or 0)" in result.stderr
    output = tmp_path / "output/location-budget-calendar.csv"
    assert not output.exists()

    _write_csv(history, [
        [*header, "Open/Closed"],
        *[[*row, "Open"] for row in sales],
        [*zero_sales, "Closed"],
    ])
    corrected = _run(tmp_path, *inputs)

    assert corrected.returncode == 0, corrected.stderr
    assert corrected.stderr == ""
    _, january, february, *_ = _read_csv(output)
    assert february[:3] == ["0017", "2027-02", "2"]
    assert int(february[3]) > 0
    assert february[4:] == ["0", "Ontario rate for reopening"]
    assert int(january[3]) + int(february[3]) == 10000


def test_dated_openings_warn_when_an_open_month_receives_zero_budget(tmp_path, inputs):
    history = tmp_path / "daily.csv"
    header, _, *sales = _read_csv(history)
    for row in sales:
        if row[1].startswith("2025-02"):
            row[2] = "0.00"
    _write_csv(history, [[*header, "Trading Day"], *[[*row, "1"] for row in sales]])

    result = _run(tmp_path, *inputs)

    assert result.returncode == 0, result.stderr
    _, january, february, *_ = _read_csv(tmp_path / "output/location-budget-calendar.csv")
    assert january[3] == "10000"
    assert february[:4] == ["0017", "2027-02", "2", "0"]
    assert result.stderr.replace("\\", "/").splitlines() == [
        "output/location-budget-calendar.csv: store '0017' is scheduled to open in 2027-02 "
        "but has a budget of CAD 0. Check historical sales, planned open days, and the annual target.",
    ]


def test_dated_openings_do_not_warn_for_a_locked_zero_budget(tmp_path, inputs):
    _write_csv(tmp_path / "closed.csv", [["Store ID", "Budget Month", "Closed Budget (CAD)"], ["0017", "2027-01", 0]])
    _write_csv(tmp_path / "targets.csv", [["Store ID", "Annual Target (CAD)"], ["0017", "10,000"]])

    result = _run(tmp_path, *inputs, "--closed-months", "closed.csv", "--annual-targets", "targets.csv")

    assert result.returncode == 0, result.stderr
    _, january, february, *_ = _read_csv(tmp_path / "output/location-budget-calendar.csv")
    assert january == ["0017", "2027-01", "2", "0", "0", "Locked budget"]
    assert february[3] == "10000"
    assert result.stderr == ""


@pytest.mark.parametrize(("problem", "location", "advice"), [
    ("missing", "line 1, column 2", "missing days 28"),
    ("duplicate", "line 31, column 2", "Keep one row per store and date"),
    ("year", "line 3, column 2", "Match the year in the monthly opening plan"),
    ("status", "line 3, column 3", "enter Open, Closed, 1, or 0"),
    ("store", "line 3, column 1", "Match a store ID in the monthly opening plan"),
])
def test_dated_openings_reject_bad_calendar_rows_without_replacing_output(tmp_path, inputs, problem, location, advice):
    rows = _calendar_rows({5, 6})
    if problem == "missing":
        rows.pop()
    elif problem == "duplicate":
        rows.append(["0017", "2027-02-01", "Open"])
    elif problem == "year":
        rows[2][1] = "2026-02-01"
    elif problem == "status":
        rows[2][2] = "yes"
    else:
        rows[2][0] = "0071"
    _write_csv(tmp_path / "dates.csv", rows)
    output = tmp_path / "keep.csv"
    output.write_bytes(b"previous report")
    result = _run(tmp_path, *inputs, "--output", output.name)

    assert result.returncode == 1
    assert result.stdout == ""
    assert f"dates.csv: {location}" in result.stderr
    assert advice in result.stderr
    assert output.read_bytes() == b"previous report"


def test_dated_openings_require_a_monthly_plan_and_protect_inputs(tmp_path, inputs):
    missing = _run(tmp_path, "daily.csv", "--location-calendar", "dates.csv")
    assert missing.returncode == 2
    assert "--location-calendar requires --location-plan" in missing.stderr

    calendar = tmp_path / "dates.csv"
    original = calendar.read_bytes()
    result = _run(tmp_path, *inputs, "--output", calendar.name)
    assert result.returncode == 1
    assert "dates.csv: output would replace an input file" in result.stderr
    assert calendar.read_bytes() == original
