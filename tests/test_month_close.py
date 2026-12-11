import csv
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def _run(directory, *args):
    return subprocess.run(
        [sys.executable, "-S", "-m", "data_report.pos_budget", *args],
        cwd=directory, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8",
                                LC_ALL="C", PYTHONUTF8="0"),
        capture_output=True, encoding="utf-8",
    )


def _close(directory, *args, month="2026-02"):
    return _run(
        directory, "actuals.csv", "--store-roster", "stores.csv", "--approved-budget", "approved.csv",
        "--revised-budget", "revised.csv", "--annual-targets", "targets.csv", "--close-month", month, *args,
    )


def _save(directory, name, text):
    (directory / name).write_text(text, encoding="utf-8-sig")


@pytest.fixture
def close_inputs(tmp_path):
    _save(tmp_path, "actuals.csv", (
        ' LOCATION  ID ,Date, NET  SALES ,Net Orders\n0017,2026/1/31,1000.25,40\n'
        '0017,2/1/2026,"1,250.50",34\n\n0017,2026-02-03,(50.25),0\n'
        'B-03,2026-01-30,1100,51\nB-03,2026-02-04,"2,600.00",57\n'
        '0017,2026-03-01,999999,90\n0017,2025-02-01,999999,90\n'
    ))
    _save(tmp_path, "stores.csv", 'Store ID,Store name\n0017,Café | East\nB-03,Sample West\nC-02,Inactive\n')
    _save(tmp_path, "targets.csv", 'Store ID,annual target (CAD)\n0017,"14,400"\nB-03,13200\n')
    _save(tmp_path, "approved.csv", (
        'Store ID,Budget month,Store budget (CAD)\n0017,2026-02,1300\n0017,2026-03,1200\n'
        'B-03,2/28/2026,1100\nB-03,2026/03/31,1100\n'
    ))
    revised = 'store id, budget month ,STATUS, store budget (CAD)\n'
    for month in range(1, 13):
        status = "Locked" if month <= 2 else "Revised"
        revised += f"0017,2026-{month:02d},{status},{ {1: 1050, 3: 1300, 12: 1250}.get(month, 1200)}\n"
        revised += f"B-03,2026-{month:02d},{status},1100\n"
    _save(tmp_path, "revised.csv", revised)
    return tmp_path


def test_month_close_balances_actuals_and_frozen_budget_separately(close_inputs):
    result = _close(close_inputs)
    assert result.returncode == 0, result.stderr
    assert result.stdout.replace("\\", "/").splitlines() == [
        "The 2026-02 group sales were CAD 1,400.25 above the approved budget.",
        "Open output/month-close.csv.",
    ]
    output = close_inputs / "output/month-close.csv"
    assert output.read_bytes().startswith(b"\xef\xbb\xbf")
    assert list(output.parent.iterdir()) == [output]
    with output.open(encoding="utf-8-sig", newline="") as stream:
        first, second = csv.DictReader(stream)
    # East February is 1,250.50 less 50.25. Less the 1,300 plan gives -99.75.
    # YTD is 1,000.25 + 1,200.25. The target less YTD is 12,199.50.
    # Frozen revision amounts are 1,050 and 1,200, so 14,400 - 2,250 = 12,150.
    assert first == {
        "Close month": "2026-02", "Store ID": "0017", "Store name": "Café | East",
        "Actual sales (CAD)": "1200.25", "Approved budget (CAD)": "1300.00", "Actual minus approved (CAD)": "-99.75",
        "Next month approved (CAD)": "1200.00", "Next month revised (CAD)": "1300.00",
        "Sales year to date (CAD)": "2200.50", "Budget left after close (CAD)": "12150.00",
        "Sales needed for annual target (CAD)": "12199.50",
    }
    assert second["Store ID"] == "B-03"
    assert second["Sales year to date (CAD)"] == "3700.00"

    result = _close(close_inputs, "--output", "manager.md", "--details")
    assert result.returncode == 0, result.stderr
    assert "annual target less frozen revised budgets" in result.stderr
    report = (close_inputs / "manager.md").read_text(encoding="utf-8")
    assert "# Month close for 2026-02" in report and "Next month is 2026-03." in report
    assert "- Revised budget from revised.csv" in report
    assert r"| 0017 | Café \| East | 1,200.25 | 1,300.00 | -99.75 |" in report
    assert "| 2,200.50 | 12,150.00 | 12,199.50 |" in report
    assert not (close_inputs / "manager.csv").exists()


def test_month_close_accepts_excel_net_sales_header(close_inputs):
    actuals = close_inputs / "actuals.csv"
    text = actuals.read_text(encoding="utf-8-sig").replace(" NET  SALES ", " Net Sales CAD ")
    _save(close_inputs, actuals.name, text)

    result = _close(close_inputs)

    assert result.returncode == 0, result.stderr
    assert "CAD 1,400.25 above the approved budget" in result.stdout


def test_month_close_accepts_monthly_actuals_from_the_ledger(close_inputs):
    _save(close_inputs, "actuals.csv", (
        'Location ID,Month,Net Sales (CAD)\n'
        '0017,2026-01,1000.25\n0017,2026-02,"1,200.25"\n'
        'B-03,2026-01,1100\nB-03,2026-02,2600\n'
        '0017,2026-03,999999\n'
    ))
    result = _close(close_inputs, "--output", "ledger-close.md")

    assert result.returncode == 0, result.stderr
    assert "CAD 1,400.25 above the approved budget" in result.stdout
    report = (close_inputs / "ledger-close.md").read_text(encoding="utf-8")
    assert "- Monthly actuals from actuals.csv" in report
    assert r"| 0017 | Café \| East | 1,200.25 | 1,300.00 | -99.75 |" in report
    assert "| 2,200.50 | 12,150.00 | 12,199.50 |" in report


@pytest.mark.parametrize("include_month", [False, True], ids=["posting-period", "prefer-month"])
def test_month_close_accepts_posting_period_export(close_inputs, include_month):
    header = ["Location", "Posting Period", "Net Sales (CAD)"]
    rows = [
        ("0017", "Jan 2026", "1,000.25", "2026-01"),
        ("0017", "Feb 2026", "1,200.25", "2026-02"),
        ("B-03", "Jan 2026", "1100", "2026-01"),
        ("B-03", "Feb 2026", "2600", "2026-02"),
        ("0017", "Mar 2026", "999999", "2026-03"),
        ("0017", "Feb 2025", "999999", "2025-02"),
    ]
    if include_month:
        header.append("Month")
        records = [(store, "Dec 2030", sales, month) for store, _, sales, month in rows]
    else:
        records = [row[:3] for row in rows]
    with (close_inputs / "actuals.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(records)

    result = _close(close_inputs, "--output", "posted-close.md")

    assert result.returncode == 0, result.stderr
    assert "CAD 1,400.25 above the approved budget" in result.stdout
    report = (close_inputs / "posted-close.md").read_text(encoding="utf-8")
    assert "- Monthly actuals from actuals.csv" in report
    assert "| 1,200.25 | 1,300.00 | -99.75 |" in report
    assert "| 2,200.50 | 12,150.00 | 12,199.50 |" in report


def test_month_close_monthly_actuals_keep_cents_and_store_names_in_bom_crlf_export(close_inputs):
    _save(close_inputs, "actuals.csv", (
        'Location ID,Month,Net Sales (CAD)\r\n'
        '0017,2026-01,1000.25\r\n0017,2026-02-28,"1,200.25"\r\n'
        'B-03,2026-01,1100\r\nB-03,2026-02,(50.09)\r\n'
    ))

    result = _close(close_inputs, "--output", "ledger-close.md")

    assert result.returncode == 0, result.stderr
    assert "CAD 1,249.84 below the approved budget" in result.stdout
    report = (close_inputs / "ledger-close.md").read_text(encoding="utf-8")
    assert "| 0017 | Caf\u00e9 \\| East | 1,200.25 |" in report
    assert "| B-03 | Sample West | -50.09 |" in report


def test_month_close_uses_daily_date_over_conflicting_month_header(close_inputs):
    baseline = _close(close_inputs, "--output", "baseline.csv")
    assert baseline.returncode == 0, baseline.stderr
    source = close_inputs / "actuals.csv"
    header, *rows = source.read_text(encoding="utf-8-sig").splitlines()
    _save(close_inputs, source.name, "\r\n".join([
        "Month," + header, *(f"2026-12,{row}" for row in rows if row),
    ]))

    result = _close(close_inputs, "--output", "with-month.csv")

    assert result.returncode == 0, result.stderr
    assert (close_inputs / "with-month.csv").read_bytes() == (close_inputs / "baseline.csv").read_bytes()


@pytest.mark.parametrize(("rows", "message"), [
    pytest.param('0017,2026-01,"1\u202f200,25"\n', "Use a decimal point", id="localized-amount"),
    pytest.param("0017,2026-01,\n", "missing amount", id="blank-amount"),
    pytest.param("0017,2026-01,1000\n", "missing actuals for 2026-02", id="only-one-row"),
    pytest.param("0017,2026-01,1000\n0017,2026-01-31,2000\n", "duplicate month 2026-01",
                 id="same-month-two-spellings"),
    pytest.param("0017,01/02/2026,1000\n0017,2026-02,1200\nB-03,2026-01,1100\nB-03,2026-02,2600\n",
                 "use the last day of the reporting month or YYYY-MM",
                 id="ambiguous-month-date"),
])
def test_month_close_rejects_incomplete_or_ambiguous_monthly_actuals(close_inputs, rows, message):
    _save(close_inputs, "actuals.csv", "Location ID,Month,Net Sales (CAD)\n" + rows)
    _save(close_inputs, "previous.csv", "previous handoff\n")

    result = _close(close_inputs, "--output", "previous.csv")

    assert result.returncode == 1
    assert result.stdout == ""
    assert "actuals.csv: line " in result.stderr and message in result.stderr
    assert (close_inputs / "previous.csv").read_text(encoding="utf-8-sig") == "previous handoff\n"


def test_month_close_rejects_localized_amount_spilling_into_unused_column(close_inputs):
    _save(close_inputs, "actuals.csv", (
        "Location ID,Month,Net Sales (CAD),\n"
        "0017,2026-01,1000,25\n0017,2026-02,1200\n"
        "B-03,2026-01,1100\nB-03,2026-02,2600\n"
    ))
    _save(close_inputs, "previous.csv", "previous handoff\n")

    result = _close(close_inputs, "--output", "previous.csv")

    assert result.returncode == 1
    assert result.stdout == ""
    assert "actuals.csv: line 2, column 4: value under an empty header" in result.stderr
    assert (close_inputs / "previous.csv").read_text(encoding="utf-8-sig") == "previous handoff\n"


def test_month_close_accepts_omitted_empty_trailing_cells(close_inputs):
    actuals = close_inputs / "actuals.csv"
    text = actuals.read_text(encoding="utf-8-sig")
    text = text.replace("Net Orders\n", "Net Orders,,\n", 1).replace("1000.25,40\n", "1000.25,40,,\n", 1)
    _save(close_inputs, actuals.name, text.replace("\n", "\r\n"))

    result = _close(close_inputs)

    assert result.returncode == 0, result.stderr
    assert "CAD 1,400.25 above the approved budget" in result.stdout


@pytest.mark.parametrize(("filename", "old", "new", "message"), [
    ("actuals.csv", '0017,2026-02-03,(50.25),0', '0017,2026-02-01,(50.25),0', "column 2 ('Date'): duplicate date"),
    ("actuals.csv", '"1,250.50"', '"1,25.50"', "column 3 ('NET  SALES'): enter a CAD amount"),
    pytest.param("actuals.csv", "2/1/2026", "13/02/2026",
                 "Convert day-first dates to YYYY-MM-DD", id="day_first_date"),
    pytest.param("actuals.csv", '"1,250.50"', "",
                 "Recover net sales before tax from the POS records. Enter 0 only for confirmed zero sales.",
                 id="missing_net_sales"),
    pytest.param("actuals.csv", "1000.25,40", "1000.25",
                 "column 4 ('Net Orders'): missing field", id="missing_named_field"),
    ("actuals.csv", "B-03,2026-01-30,1100,51\n", "", "store 'B-03' is missing actuals for 2026-01"),
    ("stores.csv", "0017,Café | East", "0017,Café | East\n0017,Duplicate", "column 1 ('Store ID'): duplicate store"),
    ("stores.csv", "0017,Café | East\n", "", "column 1 ('Store ID'): unknown store '0017'"),
    ("approved.csv", "B-03,2026/03/31,1100\n", "", "is missing approved budgets for 2026-03"),
    ("revised.csv", "2026-02,Locked,1200", "2026-02,Revised,1200", "column 3 ('STATUS'): store '0017' has an unlocked budget"),
    ("revised.csv", "2026-02,Locked,1200", "2026-02,Locked,1300", "CAD 14,500 in 2026 revised budgets"),
])
def test_month_close_input_errors_preserve_previous_output(close_inputs, filename, old, new, message):
    text = (close_inputs / filename).read_text(encoding="utf-8-sig")
    assert old in text
    _save(close_inputs, filename, text.replace(old, new))
    _save(close_inputs, "previous.csv", "previous handoff\n")
    result = _close(close_inputs, "--output", "previous.csv")
    assert result.returncode == 1
    source = "targets.csv" if filename == "stores.csv" and not new else filename
    assert f"{source}: line " in result.stderr and message in result.stderr
    assert (close_inputs / "previous.csv").read_text(encoding="utf-8-sig") == "previous handoff\n"


def test_december_close_reads_january_forecast_without_counting_it_toward_the_old_year(close_inputs):
    _save(close_inputs, "actuals.csv", "Location,Business Date,Net Sales (CAD)\n" + "\n".join(
        f"{key},2026-{month:02d}-01,{'-0.50' if month == 1 else '1500'}"
        for key in ("0017", "B-03") for month in range(1, 13)
    ))
    _save(close_inputs, "approved.csv", (
        "Store ID,Budget month,Store budget (CAD)\n0017,2026-12,1500\n0017,2027-01,1799\n"
        "B-03,2026-12,1500\nB-03,2027-01,1500\n"
    ))
    revised = (close_inputs / "revised.csv").read_text(encoding="utf-8-sig").replace("Revised", "Locked")
    _save(close_inputs, "revised.csv", revised + "0017,2027-01,Revised,1589\nB-03,2027-01,Revised,1421\n")
    result = _close(close_inputs, month="2026-12")
    assert result.returncode == 0, result.stderr
    assert "The 2026-12 group sales were equal to the approved budget." in result.stdout
    with (close_inputs / "output/month-close.csv").open(encoding="utf-8-sig", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["Close month"] == "2026-12"
    assert row["Budget left after close (CAD)"] == "0.00"
    assert row["Sales needed for annual target (CAD)"] == "-2099.50"
    assert (row["Next month approved (CAD)"], row["Next month revised (CAD)"]) == ("1799.00", "1589.00")


def test_month_close_does_not_overwrite_inputs_and_requires_its_flags(close_inputs):
    result = _close(close_inputs, "--output", "actuals.csv")
    assert result.returncode == 1
    assert "output would replace an input file" in result.stderr
    result = _run(close_inputs, "actuals.csv", "--close-month", "2026-02")
    assert result.returncode == 2
    assert "requires --store-roster, --approved-budget, --revised-budget, --annual-targets" in result.stderr
    result = _close(close_inputs, "--planned-days", "other.csv")
    assert result.returncode == 2
    assert "Remove --planned-days" in result.stderr


def test_month_close_checks_that_a_dated_budget_carries_forward_closed_months(close_inputs):
    revised = (close_inputs / "revised.csv").read_text(encoding="utf-8-sig")
    revised = revised.replace("STATUS", "Calendar basis").replace(",Locked,", ",Locked budget,")
    _save(close_inputs, "revised.csv", revised)
    result = _close(close_inputs)
    assert result.returncode == 0, result.stderr
    _save(close_inputs, "revised.csv", revised.replace("2026-01,Locked budget", "2026-01,Monthly opening plan"))
    result = _close(close_inputs)
    assert result.returncode == 1
    assert "column 3 ('Calendar basis'): store '0017' has an unlocked budget" in result.stderr


def test_month_close_documented_commands_and_output(tmp_path):
    guide = (ROOT / "docs/usage.md").read_text(encoding="utf-8")
    section = guide.split("## Build a month-close handoff\n", 1)[1].split("\n## ", 1)[0]
    commands = [part.split("\n```", 1)[0].replace("\\\n", " ") for part in section.split("```sh\n")[1:]]
    expected_summaries = [part.split("```", 1)[0] for part in section.split("```text\n")[1:]]
    (tmp_path / "examples").mkdir()
    results = []
    for line in commands:
        command = shlex.split(line)
        for path in (arg for arg in command if arg.startswith("examples/")):
            shutil.copyfile(ROOT / path, tmp_path / path)
        result = _run(tmp_path, *command[3:])
        assert result.returncode == 0, result.stderr
        results.append(result.stdout.replace("\\", "/"))
    assert results[1:] == expected_summaries
    expected_csv = section.split("```csv\n", 1)[1].split("```", 1)[0]
    assert (tmp_path / "output/month-close.csv").read_text(encoding="utf-8-sig") == expected_csv
