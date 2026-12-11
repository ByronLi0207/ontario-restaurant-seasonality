import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

from data_report import pos_budget


ROOT = Path(__file__).resolve().parents[1]
MONTHS = range(1, 13)
STORE_IDS = ("00107", "S\u00c9|02")


def _write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(rows)


def _read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream))


@pytest.fixture
def exports(tmp_path):
    sales, plan, closed, targets = [
        tmp_path / name for name in ("daily sales.csv", "opening plan.csv", "closed months.csv", "signed targets.csv")
    ]
    daily_rows = [[" business  DATE ", "LOCATION ", " Net Sales (CAD) ", "trading DAY", "Net Orders"], []]
    plan_rows = [[" STORE ID ", " budget   Month ", "PLANNED Open DAYS", "Restaurant Format"]]
    amounts = ({2: "1,250.00", 3: "2,502.50", 5: "3,750.00"}, {2: "2,000", 3: "1,000", 5: "4,000"})
    days = ({1: 14, 2: 14, 3: 28, 5: 7}, {1: 24, 2: 24, 3: 24, 5: 3})
    for index, key in enumerate(STORE_IDS):
        for month in reversed(MONTHS):
            daily_date = f"2026-{month:02d}-01" if index == 0 else f"{month}/1/2026"
            daily_rows.append([daily_date, key, amounts[index].get(month, "100.00"), 1, 47])
            if index == 0 and month == 3:
                daily_rows.append(["2026/3/2", key, "2,497.50", 1, 39])
            plan_month = f"2027-{month:02d}" if index == 0 else f"{month}/1/2027"
            plan_rows.append([key, plan_month, days[index].get(month, 0), "Full Service"])

    closed_rows = [[" Store  ID ", "Budget Month", " CLOSED Budget (CAD) "], [],
                   [STORE_IDS[0], "1/31/2027", "1,250"], [STORE_IDS[1], "2027-01-31", "2,000"]]
    target_rows = [["store id", " annual Target (CAD) "], [],
                   [STORE_IDS[1], "8,504.00"], [STORE_IDS[0], "13,254"]]
    for path, rows in ((sales, daily_rows), (plan, plan_rows), (closed, closed_rows), (targets, target_rows)):
        _write_csv(path, rows)
    return sales, plan, closed, targets


def _run_pos(directory, options):
    return subprocess.run(
        [sys.executable, "-S", "-m", "data_report.pos_budget", *options],
        cwd=directory, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8",
                                LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0"),
        capture_output=True, encoding="utf-8", timeout=15,
    )


def _run_revision(directory, exports, options=()):
    sales, plan, closed, targets = (path.name for path in exports)
    return _run_pos(directory, [sales, "--location-plan", plan, "--closed-months", closed,
                                "--annual-targets", targets, *options])


def test_revision_matches_hand_calculated_budgets_in_a_non_utf8_locale(tmp_path, exports):
    result = _run_revision(tmp_path, exports)

    assert result.returncode == 0, result.stderr
    assert result.stdout.replace("\\", "/").splitlines() == [
        "Kept 2 closed store-month budgets. All 2 stores match annual targets totaling CAD 21,758.",
        "Open output/location-budget-revision.csv.",
        "Open output/location-budget-revision-annual.csv.",
    ]
    assert result.stderr == ""
    output = tmp_path / "output/location-budget-revision.csv"
    annual = output.with_name("location-budget-revision-annual.csv")
    assert set(output.parent.iterdir()) == {output, annual}
    assert output.read_bytes().startswith(b"\xef\xbb\xbf")
    assert annual.read_bytes().startswith(b"\xef\xbb\xbf")
    header, *rows = _read_csv(output)
    assert header == ["Store ID", "Budget month", "Status", "Planned open days", "Store budget (CAD)"]
    assert len(rows) == 24

    # Multiply February, March and May daily rates by planned days. The resulting
    # ratios are 2:8:3 and 4:2:1. Apply them to the balances of 12,004 and 6,504.
    # The floors are (1846, 7387, 2770) and (3716, 1858, 929). Each store's
    # extra dollar goes to February, which has the largest remainder.
    expected_budgets = ({1: 1250, 2: 1847, 3: 7387, 5: 2770}, {1: 2000, 2: 3717, 3: 1858, 5: 929})
    expected_days = ({1: 14, 2: 14, 3: 28, 5: 7}, {1: 24, 2: 24, 3: 24, 5: 3})
    expected_targets = (13254, 8504)
    for index, (key, budget, days) in enumerate(zip(STORE_IDS, expected_budgets, expected_days)):
        for month, row in enumerate(rows[12 * index:12 * (index + 1)], start=1):
            assert row == [key, f"2027-{month:02d}", "Locked" if month == 1 else "Revised",
                           str(days.get(month, 0)), str(budget.get(month, 0))]
        assert sum(int(row[4]) for row in rows[12 * index:12 * (index + 1)]) == expected_targets[index]
    assert _read_csv(annual) == [
        ["Store ID", "Annual target (CAD)", "Store budget (CAD)"],
        *[[key, str(target), str(target)] for key, target in zip(STORE_IDS, expected_targets)],
    ]


@pytest.mark.parametrize("sales_header", ["Net Sales", "Net Sales CAD"])
def test_revision_accepts_daily_pos_header_aliases(tmp_path, exports, sales_header):
    sales = exports[0]
    header, *rows = _read_csv(sales)
    _write_csv(sales, [["Date", "Location ID", sales_header, *header[3:]], *rows])

    result = _run_revision(tmp_path, exports)

    assert result.returncode == 0, result.stderr
    annual = tmp_path / "output/location-budget-revision-annual.csv"
    assert _read_csv(annual)[1:] == [[STORE_IDS[0], "13254", "13254"], [STORE_IDS[1], "8504", "8504"]]


def test_revision_writes_one_markdown_handoff_with_escaped_keys(tmp_path, exports):
    result = _run_revision(tmp_path, exports, ("--output", "handoff/review.md", "--details"))

    assert result.returncode == 0, result.stderr
    assert result.stdout.replace("\\", "/").splitlines()[-1] == "Open handoff/review.md."
    assert "sales per open day" in result.stderr.lower()
    output = tmp_path / "handoff/review.md"
    assert list(output.parent.iterdir()) == [output]
    assert not (tmp_path / "output").exists()
    report = output.read_text(encoding="utf-8")
    assert report.startswith("# Budget revision for 2027\n")
    header, tables = report.split("| Store ID | Month | Status | Planned open days | Store budget |", 1)
    assert "Canadian dollars" in header
    assert all(path.name in header for path in exports)
    assert "| 00107 | 2027-01 | Locked | 14 | 1,250 |" in tables
    assert "| S\u00c9\\|02 | 2027-02 | Revised | 24 | 3,717 |" in tables
    assert "| Store ID | Annual target | Store budget | Difference |" in tables
    assert "| 00107 | 13,254 | 13,254 | 0 |" in tables


def test_revision_can_lock_zero_and_uses_signed_target_instead_of_plan_target(tmp_path, exports):
    _, plan, closed, _ = exports
    header, *rows = _read_csv(plan)
    # Leave restaurant format out and keep a stale amount from the annual plan.
    _write_csv(plan, [header[:3] + ["Annual Target (CAD)"], *[row[:3] + [500] for row in rows]])
    _write_csv(closed, [*_read_csv(closed), [STORE_IDS[0], "2027-05", 0]])

    result = _run_revision(tmp_path, exports)

    assert result.returncode == 0, result.stderr
    _, *rows = _read_csv(tmp_path / "output/location-budget-revision.csv")
    # Remaining 12,004 now has a 1:4 split between February and March.
    assert rows[1][4] == "2401"
    assert rows[2][4] == "9603"
    assert rows[4][2:5] == ["Locked", "7", "0"]
    assert _read_csv(tmp_path / "output/location-budget-revision-annual.csv")[1] == [STORE_IDS[0], "13254", "13254"]


@pytest.mark.parametrize(("restaurant_format", "expected"), [
    (None, [2288, 9153, 563]), ("limited_service", [2286, 9144, 574]),
])
def test_revision_uses_the_ontario_rate_for_a_reopening(tmp_path, exports, restaurant_format, expected):
    sales, plan, _, _ = exports
    sales_header, *sales_rows = _read_csv(sales)
    for row in sales_rows:
        if row[:2] == ["2026-05-01", STORE_IDS[0]]:
            row[2:] = ["0", "0", "0"]
    _write_csv(sales, [sales_header, *sales_rows])
    plan_header, *plan_rows = _read_csv(plan)
    if restaurant_format is None:
        _write_csv(plan, [plan_header[:-1], *[row[:-1] for row in plan_rows]])
    else:
        for row in plan_rows:
            if row[0] == STORE_IDS[0]:
                row[-1] = restaurant_format
        _write_csv(plan, [plan_header, *plan_rows])

    result = _run_revision(tmp_path, exports)

    assert result.returncode == 0, result.stderr
    _, *rows = _read_csv(tmp_path / "output/location-budget-revision.csv")
    # Base R medians from the snapshot give scaled May rates of CAD 615.4977
    # (full service) and CAD 627.3889 (limited service). Apply the three weights
    # 17,500, 70,000 and 7 times the May rate to the CAD 12,004 balance.
    assert [int(rows[month - 1][4]) for month in (2, 3, 5)] == expected


def test_revision_awards_equal_remainders_to_earlier_months(tmp_path, exports):
    _, plan, _, targets = exports
    plan_header, *plan_rows = _read_csv(plan)
    days = {"2027-02": 12, "2027-03": 6, "2027-05": 4}
    for row in plan_rows:
        if row[0] == STORE_IDS[0] and row[1] in days:
            row[2] = days[row[1]]
    _write_csv(plan, [plan_header, *plan_rows])
    target_header, blank, second_store, _ = _read_csv(targets)
    _write_csv(targets, [target_header, blank, second_store, [STORE_IDS[0], 1251]])

    result = _run_revision(tmp_path, exports)

    assert result.returncode == 0, result.stderr
    _, *rows = _read_csv(tmp_path / "output/location-budget-revision.csv")
    # Each month has a weight of exactly 15,000 and one third of the spare dollar.
    assert [rows[month - 1][4] for month in (2, 3, 5)] == ["1", "0", "0"]


def test_revision_accepts_an_empty_close_file_and_no_remaining_budget(tmp_path, exports):
    _, plan, closed, targets = exports
    close_header, *_ = _read_csv(closed)
    _write_csv(closed, [close_header])
    plan_header, *plan_rows = _read_csv(plan)
    for row in plan_rows:
        if row[0] == STORE_IDS[0]:
            row[2] = 0
    _write_csv(plan, [plan_header, *plan_rows])
    target_header, blank, second_store, _ = _read_csv(targets)
    _write_csv(targets, [target_header, blank, second_store, [STORE_IDS[0], 0]])

    result = _run_revision(tmp_path, exports)

    assert result.returncode == 0, result.stderr
    _, *rows = _read_csv(tmp_path / "output/location-budget-revision.csv")
    assert all(row[2:5] == ["Revised", "0", "0"] for row in rows[:12])
    assert _read_csv(tmp_path / "output/location-budget-revision-annual.csv")[1] == [STORE_IDS[0], "0", "0"]
    assert sum(int(row[4]) for row in rows[12:]) == 8504


@pytest.mark.parametrize(("file_index", "new_row", "column", "hint"), [
    (2, (STORE_IDS[0], "2027/1/1", "100"), "column 2", "duplicate"),
    (2, (STORE_IDS[0], "2027-02", "1,25"), "column 3", "CAD amount"),
    (2, (STORE_IDS[0], "2027-02", "1.25"), "column 3", "whole CAD dollars"),
    (2, (STORE_IDS[0], "2028-01", "100"), "column 2", "2027"),
    (2, ("UNLISTED", "2027-03", "100"), "column 1", "store ID"),
    (3, (STORE_IDS[0], "13254"), "column 1", "duplicate"),
    (3, ("UNLISTED", "13254"), "column 1", "store ID"),
])
def test_revision_diagnoses_bad_export_rows_and_keeps_the_last_output(
    tmp_path, exports, file_index, new_row, column, hint,
):
    source = exports[file_index]
    rows = _read_csv(source)
    _write_csv(source, [*rows, new_row])
    output = tmp_path / "existing.csv"
    output.write_bytes(b"approved monthly budget\r\n")

    result = _run_revision(tmp_path, exports, ("--output", output.name))

    assert result.returncode == 1
    assert result.stdout == ""
    for detail in (source.name, f"line {len(rows) + 1}", column, hint):
        assert detail.casefold() in result.stderr.casefold()
    assert output.read_bytes() == b"approved monthly budget\r\n"


@pytest.mark.parametrize(("amount", "hint"), [(1000, "exceed"), (1251, "open")])
def test_revision_diagnoses_a_balance_that_cannot_be_allocated(tmp_path, exports, amount, hint):
    _, plan, _, targets = exports
    header, *rows = _read_csv(plan)
    for row in rows:
        if row[0] == STORE_IDS[0] and row[1] != "2027-01":
            row[2] = 0
    _write_csv(plan, [header, *rows])
    target_header, blank, second_store, _ = _read_csv(targets)
    _write_csv(targets, [target_header, blank, second_store, [STORE_IDS[0], amount]])

    result = _run_revision(tmp_path, exports)

    assert result.returncode == 1
    assert result.stdout == ""
    for detail in (STORE_IDS[0], "line", "column", hint):
        assert detail.casefold() in result.stderr.casefold()
    assert any(path.name in result.stderr for path in exports[1:])
    assert not (tmp_path / "output").exists()


def test_revision_requires_a_signed_target_for_every_store(tmp_path, exports):
    targets = exports[-1]
    _write_csv(targets, _read_csv(targets)[:-1])

    result = _run_revision(tmp_path, exports)

    assert result.returncode == 1
    assert result.stdout == ""
    for detail in (targets.name, "line 1", "column", STORE_IDS[0], "target"):
        assert detail.casefold() in result.stderr.casefold()
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize(("options", "hint"), [
    (("--location-plan", "plan.csv", "--closed-months", "close.csv"), "--annual-targets"),
    (("--location-plan", "plan.csv", "--annual-targets", "target.csv"), "--closed-months"),
    (("--closed-months", "close.csv", "--annual-targets", "target.csv"), "--location-plan"),
    (("--location-plan", "plan.csv", "--closed-months", "close.csv", "--annual-targets", "target.csv",
      "--output", "revision.xlsx"), ".csv or .md"),
])
def test_revision_requires_both_close_inputs_an_opening_plan_and_a_supported_format(tmp_path, options, hint):
    result = _run_pos(tmp_path, ["pos.csv", *options])

    assert result.returncode == 2
    assert hint in result.stderr
    assert result.stdout == ""
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("annual_collision", [False, True])
def test_revision_does_not_overwrite_its_inputs(tmp_path, exports, annual_collision):
    closed = exports[2]
    before = closed.read_bytes()
    output = closed
    if annual_collision:
        renamed = closed.with_name("revision-annual.csv")
        closed.rename(renamed)
        closed = renamed
        exports = (*exports[:2], closed, exports[3])
        output = closed.with_name("revision.csv")

    result = _run_revision(tmp_path, exports, ("--output", output.name))

    assert result.returncode == 1
    assert result.stdout == ""
    assert "output would replace an input file" in result.stderr
    assert closed.read_bytes() == before


def test_revision_preserves_its_pair_when_monthly_replace_fails(tmp_path, exports, monkeypatch, capsys):
    output = tmp_path / "revision.csv"
    annual = tmp_path / "revision-annual.csv"
    before = b"previous monthly budget", b"previous annual budget"
    for path, payload in zip((output, annual), before):
        path.write_bytes(payload)

    replace = Path.replace

    def fail_monthly_replace(path, destination):
        if destination == output:
            raise PermissionError("Monthly file is open in another application.")
        return replace(path, destination)

    monkeypatch.setattr(Path, "replace", fail_monthly_replace)
    sales, plan, closed, targets = map(str, exports)
    assert pos_budget.main([sales, "--location-plan", plan, "--closed-months", closed, "--annual-targets",
                            targets, "--output", str(output)]) == 1
    result = capsys.readouterr()
    assert result.out == ""
    assert "Monthly file is open" in result.err
    assert (output.read_bytes(), annual.read_bytes()) == before


@pytest.mark.parametrize("legacy", [False, True])
def test_revision_csv_compares_with_an_existing_plan_and_checks_its_annual_totals(tmp_path, exports, legacy):
    approved = tmp_path / "approved.csv"
    approved_budgets = ({1: 1250, 2: 1947, 3: 7287, 5: 2770}, {1: 2000, 2: 3717, 3: 1858, 5: 929})
    rows = [["Store ID", "Budget month", "Store budget (CAD)", "Ontario budget (CAD)"]]
    for key, budget in zip(STORE_IDS, approved_budgets):
        for month in MONTHS:
            amount = budget.get(month, 0)
            rows.append([key, f"2027-{month:02d}", amount, amount])
    _write_csv(approved, rows)
    revised = tmp_path / "revision.csv"
    revision = _run_revision(tmp_path, exports, ("--output", revised.name))
    assert revision.returncode == 0, revision.stderr
    annual = tmp_path / "revision-annual.csv"
    if legacy:
        header, *monthly = _read_csv(revised)
        _, *targets = _read_csv(annual)
        _write_csv(revised, [
            [*header, "Annual target (CAD)", "Difference (CAD)"],
            *[[*row, "", ""] for row in monthly],
            *[[key, "2027", "Annual check", "", actual, target, 0] for key, target, actual in targets],
        ])
        annual.unlink()

    options = [approved.name, "--compare-with", revised.name, "--budget-month", "2027-02"]
    result = _run_pos(tmp_path, options)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0] == "The 2027-02 group budget falls by CAD 100, from CAD 5,664 to CAD 5,564."
    assert "Annual targets stay the same and total CAD 21,758." in result.stdout
    output = tmp_path / "output/location-budget-comparison.csv"
    _, *change_rows = _read_csv(output)
    assert change_rows == [["2027-02", STORE_IDS[0], "1947", "1847", "-100"],
                           ["2027-02", STORE_IDS[1], "3717", "3717", "0"]]

    approval = _run_pos(tmp_path, [*options, "--output", "approval.md"])
    assert approval.returncode == 0, approval.stderr
    report = (tmp_path / "approval.md").read_text(encoding="utf-8")
    assert "| 2027-03 | 9,145 | 9,245 | 100 |" in report
    assert "| 2027-01 |" not in report
    if not legacy:
        assert annual.name in report.split("|", 1)[0]
        previous_annual = annual.read_bytes()
        collision = _run_pos(tmp_path, [*options, "--output", annual.name])
        assert collision.returncode == 1
        assert "output would replace an input file" in collision.stderr
        assert annual.read_bytes() == previous_annual

    source = revised if legacy else annual
    rows = _read_csv(source)
    rows[-2][5 if legacy else 1] = "13255"
    _write_csv(source, rows)
    previous = output.read_bytes()
    invalid = _run_pos(tmp_path, options)

    assert invalid.returncode == 1
    assert invalid.stdout == ""
    assert source.name in invalid.stderr
    assert "annual" in invalid.stderr.lower()
    assert output.read_bytes() == previous


@pytest.mark.parametrize(("problem", "hint"), [
    ("missing file", "keep it beside the monthly CSV"),
    ("wrong total", "column 3"),
    ("repeated store", "duplicate annual check"),
    ("wrong store", "absent from the monthly budget"),
    ("missing store", "missing annual checks"),
])
def test_comparison_requires_the_matching_annual_csv(tmp_path, exports, problem, hint):
    revision = _run_revision(tmp_path, exports, ("--output", "revised.csv"))
    assert revision.returncode == 0, revision.stderr
    annual = tmp_path / "revised-annual.csv"
    header, first, second = _read_csv(annual)
    if problem == "missing file":
        annual.unlink()
    elif problem == "wrong total":
        _write_csv(annual, [header, [*first[:2], "9999"], second])
    elif problem == "repeated store":
        _write_csv(annual, [header, first, second, first])
    elif problem == "wrong store":
        _write_csv(annual, [header, first, ["extra", *second[1:]]])
    else:
        _write_csv(annual, [header, second])

    result = _run_pos(tmp_path, ["revised.csv", "--compare-with", "revised.csv", "--budget-month", "2027-02"])
    assert result.returncode == 1
    assert result.stdout == ""
    assert annual.name in result.stderr
    assert hint.casefold() in result.stderr.casefold()
    assert not (tmp_path / "output").exists()
