import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
HEADER = ["Store ID", "Budget month", "Store budget (CAD)", "Ontario budget (CAD)"]
DEFAULT_OUTPUT = Path("output/location-budget-comparison.csv")


def _write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(rows)


def _read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream))


def _compare(directory, original, adjusted, *options, month="2027-02"):
    arguments = [str(original), "--compare-with", str(adjusted)]
    if month is not None:
        arguments.extend(("--budget-month", month))
    return subprocess.run(
        [sys.executable, "-S", "-m", "data_report.pos_budget", *arguments, *options],
        cwd=directory, capture_output=True, encoding="utf-8", timeout=15,
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8",
                 LC_ALL="C", PYTHONCOERCECLOCALE="0", PYTHONUTF8="0"),
    )


@pytest.fixture
def budgets(tmp_path):
    original = tmp_path / "original budget.csv"
    adjusted = tmp_path / "adjusted budget.csv"
    original_rows = [[*HEADER, "Planned open days"]]
    adjusted_rows = [
        [" location ", " BUDGET  MONTH ", "Store BUDGET (cad)", " ontario Budget (CAD) ", "Notes",
         " planned OPEN days "],
        [],
    ]
    # Store 0017 moves 300 from February, sending 200 to January and 100 to March.
    # Store 17 moves 100 from April to February. Ontario's per-store targets stay fixed.
    for store_id, old, new, ontario in (
        ("0017", [1250, 1600, 1500] + [1250] * 9, [1450, 1300, 1600] + [1250] * 9, 1300),
        ("17", [2000] * 12, [2000, 2100, 2000, 1900] + [2000] * 8, 2000),
    ):
        for month, old_amount in enumerate(old, start=1):
            original_rows.append([store_id, f"2027-{month:02d}", old_amount, ontario, 24])
        for month, new_amount in reversed(list(enumerate(new, start=1))):
            date = f"{month}/1/2027" if month % 2 else f"2027/{month}/1"
            days = 16 if store_id == "0017" and month == 2 else 24
            adjusted_rows.append([store_id, date, f"{new_amount:,}", f"{ontario:,}.00", "", days])

    _write_csv(original, original_rows)
    _write_csv(adjusted, adjusted_rows)
    return original, adjusted


def test_comparison_csv_contains_only_the_selected_month_by_store(tmp_path, budgets):
    result = _compare(tmp_path, *budgets)
    assert result.returncode == 0, result.stderr
    output = tmp_path / DEFAULT_OUTPUT
    assert output.read_bytes().startswith(b"\xef\xbb\xbf")
    assert _read_csv(output) == [
        ["Period", "Store ID", "Original (CAD)", "Adjusted (CAD)", "Change (CAD)"],
        ["2027-02", "0017", "1600", "1300", "-300"],
        ["2027-02", "17", "2000", "2100", "100"],
    ]
    assert result.stdout.replace("\\", "/").splitlines() == [
        "The 2027-02 group budget falls by CAD 200, from CAD 3,600 to CAD 3,400.",
        f"Open {DEFAULT_OUTPUT.as_posix()}.",
        "Annual targets stay the same and total CAD 39,600.",
    ]
    assert list(output.parent.iterdir()) == [output]


def test_comparison_csv_can_export_both_planned_open_day_counts(tmp_path, budgets):
    result = _compare(tmp_path, *budgets, "--include-open-days")

    assert result.returncode == 0, result.stderr
    assert _read_csv(tmp_path / DEFAULT_OUTPUT) == [
        ["Period", "Store ID", "Original (CAD)", "Adjusted (CAD)", "Change (CAD)",
         "Original planned open days", "Adjusted planned open days"],
        ["2027-02", "0017", "1600", "1300", "-300", "24", "16"],
        ["2027-02", "17", "2000", "2100", "100", "24", "24"],
    ]


def test_comparison_open_days_preserve_unicode_ids_zero_and_leap_day(tmp_path, budgets):
    for path, count in zip(budgets, ("00", "29")):
        rows = _read_csv(path)
        rows[0].append("Open days")
        for row in rows[1:]:
            if row:
                row[1] = row[1].replace("2027", "2028")
                if row[0] == "17":
                    row[0] = "Caf\u00e9-02"
                    if row[1] in ("2028-02", "2028/2/1"):
                        row[-1] = count
                row.append("31")
        _write_csv(path, rows)

    result = _compare(tmp_path, *budgets, "--include-open-days", month="2028-02")

    assert result.returncode == 0, result.stderr
    assert _read_csv(tmp_path / DEFAULT_OUTPUT)[2] == [
        "2028-02", "Caf\u00e9-02", "2000", "2100", "100", "0", "29",
    ]


@pytest.mark.parametrize(("problem", "expected"), [
    ("", "missing day count"),
    ("24,5", "invalid day count '24,5'"),
    ("29", "from 0 to 28 for 2027-02"),
    ("missing-header", "missing required header"),
    ("duplicate-header", "duplicate header"),
    ("one-row", "is missing 2027-01"),
])
def test_comparison_open_days_reject_invalid_or_incomplete_inputs(tmp_path, budgets, problem, expected):
    original = budgets[0]
    rows = _read_csv(original)
    if problem == "missing-header":
        for row in rows:
            row.pop()
    elif problem == "duplicate-header":
        for row in rows:
            row.append(row[-1])
    elif problem == "one-row":
        rows = [rows[0], rows[2]]
    else:
        rows[2][-1] = problem
    _write_csv(original, rows)
    output = tmp_path / "keep.csv"
    output.write_bytes(b"previous upload")

    result = _compare(tmp_path, *budgets, "--include-open-days", "--output", output.name)

    assert result.returncode == 1
    assert result.stdout == ""
    assert expected in result.stderr
    assert output.read_bytes() == b"previous upload"


def test_comparison_open_days_reject_unquoted_decimal_under_empty_header(tmp_path, budgets):
    original, _ = budgets
    lines = original.read_text(encoding="utf-8-sig").splitlines()
    lines[0] += ","
    lines[2] += ",5"
    original.write_bytes(("\ufeff" + "\r\n".join(lines) + "\r\n").encode("utf-8"))
    output = tmp_path / "keep.csv"
    output.write_bytes(b"previous upload")

    result = _compare(tmp_path, *budgets, "--include-open-days", "--output", output.name)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "line 3, column 6: value under an empty header" in result.stderr
    assert output.read_bytes() == b"previous upload"


def test_comparison_open_days_requires_csv_comparison(tmp_path, budgets):
    result = _compare(tmp_path, *budgets, "--include-open-days", "--output", "approval.md")
    assert result.returncode == 2
    assert "--include-open-days requires a CSV output path." in result.stderr
    assert not (tmp_path / "approval.md").exists()

    result = _compare(tmp_path, *budgets, "--include-open-days", month=None)
    assert result.returncode == 2
    assert "--compare-with requires --budget-month" in result.stderr


@pytest.mark.parametrize(("before_days", "after_days", "expected_days"), [("0", "", "0 → —"), ("25", "25", "25")])
def test_comparison_writes_a_single_markdown_report(tmp_path, budgets, before_days, after_days, expected_days):
    store = "Caf\u00e9|02"
    for path in budgets:
        rows = _read_csv(path)
        for row in rows[1:]:
            if row and row[0] == "17":
                row[0] = store
                if row[1] == "2027-02":
                    row[-1] = before_days
                elif row[1] == "2027/2/1":
                    row[-1] = after_days
        _write_csv(path, rows)

    output = tmp_path / "approval.md"
    result = _compare(tmp_path, *budgets, "--output", output.name, "--details")
    assert result.returncode == 0, result.stderr
    assert "adjusted minus original" in result.stderr
    assert "sum of its monthly Ontario budgets" in result.stderr
    report = output.read_text(encoding="utf-8")
    first_table = report.index("|")
    for metadata in ("2027-02", "Canadian dollars", budgets[0].name, budgets[1].name, "original → adjusted"):
        assert metadata in report[:first_table]
    plain = report.replace(",", "").replace("**", "")
    assert "| Store ID | Original | Adjusted | Change | Planned open days |" in report
    assert "| 0017 | 1600 | 1300 | -300 | 24 → 16 |" in plain
    assert "| Group total | 3600 | 3400 | -200 |  |" in plain
    assert "| 2027-04 | 3250 | 3150 | -100 |" in plain
    assert "| Group total | 39600 | 39600 | 0 | Target unchanged |" in plain
    assert result.stdout.splitlines()[1] == "Open approval.md."
    escaped_store = store.replace("|", "\\|")
    assert f"| {escaped_store} | 2000 | 2100 | 100 | {expected_days} |" in plain
    assert set(tmp_path.iterdir()) == {*budgets, output}


def test_comparison_reports_changed_targets_even_when_the_group_target_is_unchanged(tmp_path, budgets):
    adjusted = budgets[1]
    rows = _read_csv(adjusted)
    for row in rows:
        if row[:2] == ["0017", "2027/6/1"]:
            row[2:4] = ["1300", "1350"]
        if row[:2] == ["17", "2027/6/1"]:
            row[2:4] = ["1950", "1950"]
    _write_csv(adjusted, rows)

    result = _compare(tmp_path, *budgets, "--output", "approval.md")
    assert result.returncode == 0, result.stderr
    assert "Annual targets change for 2 stores. The group target stays at CAD 39,600." in result.stdout
    report = (tmp_path / "approval.md").read_text(encoding="utf-8")
    assert "| 0017 | 15,600 | 15,650 | 50 | Target changed |" in report
    assert "| 17 | 24,000 | 23,950 | -50 | Target changed |" in report
    assert "| **Group total** | 39,600 | 39,600 | 0 | Store targets changed |" in report
    assert "2027-06" not in report


def test_comparison_distinguishes_same_named_sources_and_shows_no_group_change(tmp_path, budgets):
    original, adjusted = (tmp_path / label / "exports/location-budget.csv" for label in ("original", "adjusted"))
    rows = _read_csv(budgets[0])
    for path in (original, adjusted):
        path.parent.mkdir(parents=True)
        _write_csv(path, [row[:-1] for row in rows])

    result = _compare(tmp_path, original, adjusted, "--output", "approval.md")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0] == "The 2027-02 group budget stays at CAD 3,600."
    report = (tmp_path / "approval.md").read_text(encoding="utf-8")
    for label in ("original", "adjusted"):
        assert f"{label}/exports/location-budget.csv" in report
    assert "Planned open days" not in report
    assert "The group budget stays the same in the other months." in report


@pytest.mark.parametrize(("records", "line", "column", "hint"), [
    ([[], ["0017", "2/29/2027", 100, 100]], "line 3", "Budget month", "valid date"),
    ([[], ["0017", "2027-02", "1,20", 100]], "line 3", "Store budget (CAD)", "CAD"),
    ([[], ["0017", "2027-02", 100, "100.25"]], "line 3", "Ontario budget (CAD)", "whole"),
    (
        [["0017", "2027-02", 100, 100], ["0017", "2/1/2027", 100, 100]],
        "line 3", "Budget month", "duplicate",
    ),
], ids=["date", "thousands", "cents", "duplicate"])
def test_comparison_diagnoses_bad_records_without_touching_existing_report(
    tmp_path, budgets, records, line, column, hint,
):
    adjusted = budgets[1]
    _write_csv(adjusted, [HEADER, *records])
    output = tmp_path / "approval.csv"
    output.write_bytes(b"previous report\r\n")

    result = _compare(tmp_path, *budgets, "--output", output.name)
    assert result.returncode == 1
    assert result.stdout == ""
    assert output.read_bytes() == b"previous report\r\n"
    for detail in (adjusted.name, line, "column", column, hint):
        assert detail.casefold() in result.stderr.casefold()


@pytest.mark.parametrize("problem", ["missing month", "missing store", "wrong year", "target mismatch"])
def test_comparison_rejects_incomplete_or_incompatible_exports(tmp_path, budgets, problem):
    adjusted = budgets[1]
    rows = _read_csv(budgets[0])
    if problem == "missing month":
        rows.pop()
        detail = "2027-12"
    elif problem == "missing store":
        rows = [rows[0], *[row for row in rows[1:] if row[0] != "0017"]]
        detail = "0017"
    elif problem == "wrong year":
        for row in rows[1:]:
            row[1] = row[1].replace("2027", "2028")
        detail = "expected budget year 2027"
    else:
        rows[-1][3] = "1999"
        detail = "rebuild the monthly budget"
    _write_csv(adjusted, rows)

    result = _compare(tmp_path, *budgets)
    assert result.returncode == 1
    assert result.stdout == ""
    assert adjusted.name in result.stderr
    assert detail in result.stderr.casefold()
    assert not (tmp_path / DEFAULT_OUTPUT).exists()


@pytest.mark.parametrize(("month", "options", "hint"), [
    (None, (), "--budget-month"),
    ("02/2027", (), "YYYY-MM"),
    ("2027-02", ("--location-plan", "plan.csv"), "--location-plan"),
    ("2027-02", ("--output", "review.xlsx"), ".md"),
])
def test_comparison_rejects_invalid_options(tmp_path, budgets, month, options, hint):
    result = _compare(tmp_path, *budgets, *options, month=month)
    assert result.returncode == 2
    assert result.stdout == ""
    assert hint in result.stderr
    assert set(tmp_path.iterdir()) == set(budgets)


@pytest.mark.parametrize("input_index", [0, 1])
def test_comparison_will_not_replace_an_input(tmp_path, budgets, input_index):
    protected = budgets[input_index]
    previous = protected.read_bytes()
    result = _compare(tmp_path, *budgets, "--output", protected.name)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "replace" in result.stderr and protected.name in result.stderr
    assert protected.read_bytes() == previous
