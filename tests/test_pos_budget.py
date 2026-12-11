import csv
import os
import shlex
import subprocess
import sys
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from itertools import combinations
from pathlib import Path

import pytest

from data_report import pos_budget


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/pos-monthly-sales.csv"
LOCATION_SALES = ROOT / "examples/multi-location-pos.csv"
LOCATION_PLAN = ROOT / "examples/multi-location-plan.csv"
SNAPSHOT = ROOT / "data/ontario_restaurant_sales_2022_2025.csv"
BUDGET = 960_000


def _run_budget(directory, source, series="full_service", annual_budget=BUDGET, options=()):
    return subprocess.run(
        [
            sys.executable, "-m", "data_report.pos_budget", str(source),
            "--series", series, "--annual-budget-cad", str(annual_budget),
            *options,
        ],
        cwd=directory,
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8"),
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )


def _min_error_allocation(shares, dollars):
    # Try each way of giving the spare dollars to months with fractional quotas.
    quotas = [share * dollars for share in shares]
    floors = [quota.numerator // quota.denominator for quota in quotas]
    candidates = [month for month, quota in enumerate(quotas) if quota.denominator != 1]

    def error(months):
        return sum(abs(floor + (month in months) - quota)
                   for month, (floor, quota) in enumerate(zip(floors, quotas)))

    rounded_up = min(combinations(candidates, dollars - sum(floors)), key=error)
    return [floor + (month in rounded_up) for month, floor in enumerate(floors)]


def _ontario_shares(series):
    years = {}
    with SNAPSHOT.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["series"] == series:
                year, month = row["reference_month"].split("-")
                years.setdefault(year, {})[int(month)] = int(row["receipts_cad_thousands"])

    # The annual index is proportional to each month's fraction of the annual
    # sales, so the common index scale cancels when the medians are normalized.
    year_shares = [{month: Fraction(value, sum(sales.values()))
                    for month, value in sales.items()} for sales in years.values()]
    medians = []
    for month in range(1, 13):
        _, second, third, _ = sorted(shares[month] for shares in year_shares)
        medians.append((second + third) / 2)
    return [value / sum(medians) for value in medians]


def _percentage(share):
    return f"{Decimal(share.numerator * 100) / Decimal(share.denominator):.4f}"


def test_pos_budget_help_identifies_required_monthly_options():
    result = subprocess.run(
        [sys.executable, "-m", "data_report.pos_budget", "--help"],
        cwd=ROOT, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        capture_output=True, encoding="utf-8", timeout=15,
    )

    assert result.returncode == 0, result.stderr
    help_text = " ".join(result.stdout.split())
    assert ("--series {full_service,limited_service} Restaurant format. "
            "Required for monthly POS sales.") in help_text
    assert ("--annual-budget-cad ANNUAL_BUDGET_CAD Target in whole CAD dollars. "
            "Required for monthly POS sales.") in help_text


@pytest.mark.parametrize("series", ["full_service", "limited_service"])
def test_example_pos_budget_agrees_with_independent_calculation(tmp_path, series):
    assert not list(tmp_path.iterdir())
    result = _run_budget(tmp_path, EXAMPLE, series)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    output = list(csv.DictReader(result.stdout.splitlines()))

    with EXAMPLE.open(encoding="utf-8-sig", newline="") as stream:
        actuals = sorted(
            (row["month"], Decimal(row["net_sales_cad"].replace(",", "")))
            for row in csv.DictReader(stream)
        )
    store = [Fraction(sales) / Fraction(sum(value for _, value in actuals))
             for _, sales in actuals]
    ontario = _ontario_shares(series)
    store_budget = _min_error_allocation(store, BUDGET)
    ontario_budget = _min_error_allocation(ontario, BUDGET)

    assert len(output) == len(actuals) == 12
    for month, (source_month, sales) in enumerate(actuals):
        assert output[month] == {
            "source_month": source_month,
            "net_sales_cad": f"{sales:.2f}",
            "store_share_pct": _percentage(store[month]),
            "ontario_share_pct": _percentage(ontario[month]),
            "share_gap_pp": _percentage(store[month] - ontario[month]),
            "store_budget_cad": str(store_budget[month]),
            "ontario_budget_cad": str(ontario_budget[month]),
        }
    assert sum(int(row["store_budget_cad"]) for row in output) == BUDGET
    assert sum(int(row["ontario_budget_cad"]) for row in output) == BUDGET


@pytest.mark.parametrize(("header", "blank_row", "january"), [
    ("Location,NET_SALES_CAD,MoNtH", "", 'Main,"$1,200.50",2025-01'),
    (" Location , NET Sales CAD , MoNtH ", "", 'Main,"$1,200.50",2025-01'),
    ("Location,NET_SALES_CAD,MoNtH", ", ,", 'Main,"$1,200.50",2025-01'),
    ("Location,NET_SALES_CAD,MoNtH", "", 'Main, "$1,200.50",2025-01'),
], ids=["original-export", "header-spaces", "empty-cells", "space-before-quote"])
def test_pos_budget_reads_export_with_bom_crlf_grouping_and_reordered_headers(
    tmp_path, header, blank_row, january,
):
    source = tmp_path / "export.csv"
    lines = ["", header, blank_row, "Main,0,2025-02", january]
    lines.extend(f"Main,1000,2025-{month:02d}" for month in range(3, 13))
    source.write_bytes(("\ufeff" + "\r\n".join(lines) + "\r\n").encode("utf-8"))

    result = _run_budget(tmp_path, source)
    assert result.returncode == 0, result.stderr
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert len(rows) == 12
    assert rows[0]["source_month"] == "2025-01"
    assert rows[0]["net_sales_cad"] == "1200.50"
    assert rows[1]["source_month"] == "2025-02"
    assert rows[1]["store_budget_cad"] == "0"


def test_pos_budget_accepts_compact_months_in_sales_and_opening_plan(tmp_path):
    sales = tmp_path / "sales.csv"
    sales.write_text("period,net_sales_cad,days_open\n" + "".join(
        f"2024{month:02d},2500,25\n" for month in range(1, 13)
    ), encoding="utf-8")
    plan = tmp_path / "plan.csv"
    plan.write_text("month,planned_days\n" + "".join(
        f"2025{month:02d},25\n" for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, sales, options=("--month-column", "period", "--planned-days", str(plan)))

    assert result.returncode == 0, result.stderr
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert [row["source_month"] for row in rows] == [f"2024-{month:02d}" for month in range(1, 13)]
    assert [row["budget_month"] for row in rows] == [f"2025-{month:02d}" for month in range(1, 13)]
    assert [row["store_budget_cad"] for row in rows] == ["80000"] * 12


def test_pos_budget_reads_opening_schedule_export_headers(tmp_path):
    sales = ROOT / "examples/pos-sales-days.csv"
    standard_plan = ROOT / "examples/pos-planned-days.csv"
    exported_plan = tmp_path / "opening-schedule.csv"
    exported_plan.write_text(
        standard_plan.read_text(encoding="utf-8").replace("month,planned_days", "Report Month,Planned Open Days", 1),
        encoding="utf-8",
    )

    standard = _run_budget(tmp_path, sales, options=("--planned-days", str(standard_plan)))
    exported = _run_budget(tmp_path, sales, options=("--planned-days", str(exported_plan)))

    assert standard.returncode == 0, standard.stderr
    assert exported.returncode == 0, exported.stderr
    assert exported.stdout == standard.stdout
    assert exported.stderr == standard.stderr


def test_opening_schedule_export_prefers_canonical_columns_in_bom_crlf_file(tmp_path):
    sales = ROOT / "examples/pos-sales-days.csv"
    standard = ROOT / "examples/pos-planned-days.csv"
    export = tmp_path / "opening-schedule.csv"
    rows = standard.read_text(encoding="utf-8").splitlines()[1:]
    lines = ["Report Month,Planned Open Days,month,planned_days,Calendar Revision,"]
    lines.extend(f"2027-12,31,{row},F\u00eate," for row in rows)
    export.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8-sig"))

    expected = _run_budget(tmp_path, sales, options=("--planned-days", str(standard)))
    result = _run_budget(tmp_path, sales, options=("--planned-days", str(export)))

    assert result.returncode == expected.returncode == 0, result.stderr
    assert result.stdout == expected.stdout


@pytest.mark.parametrize(("header", "first_row", "append_months", "message"), [
    pytest.param("Report Month,Planned Open Days", "2026-01,", True, "missing day count", id="blank-count"),
    pytest.param("Report Month,Planned Open Days", '2026-01,"26,0"', True, "invalid day count", id="decimal-count"),
    pytest.param("Report Month,Planned Open Days", "2026-01,26", False, "missing months 2026-02", id="only-one-row"),
    pytest.param("Report Month,Planned Open Days,", "2026-01,26,5", True, "value under an empty header",
                 id="unquoted-decimal-with-unused-header"),
])
def test_opening_schedule_export_rejects_bad_counts_and_short_plans(
    tmp_path, header, first_row, append_months, message,
):
    plan = tmp_path / "opening-schedule.csv"
    rows = [header, first_row]
    if append_months:
        rows.extend(f"2026-{month:02d},22" for month in range(2, 13))
    plan.write_text("\n".join(rows) + "\n", encoding="utf-8")

    result = _run_budget(tmp_path, ROOT / "examples/pos-sales-days.csv", options=("--planned-days", str(plan)))

    assert result.returncode == 1
    assert result.stdout == ""
    assert "opening-schedule.csv: line " in result.stderr and message in result.stderr


@pytest.mark.parametrize(("month", "label"), [(1, "Jan\u00a02024"), (9, "Sept 2024")])
def test_pos_budget_accepts_month_labels_from_spreadsheets(tmp_path, month, label):
    source = tmp_path / "spreadsheet-export.csv"
    months = [f"2024-{number:02d}" for number in range(1, 13)]
    labels = months.copy()
    labels[month - 1] = label
    lines = ["Report Month,Net Sales"] + [f'{value},"$1,200.50"' for value in labels]
    source.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8-sig"))

    result = _run_budget(tmp_path, source)

    assert result.returncode == 0, result.stderr
    assert result.stderr == "Used POS columns 'Report Month' and 'Net Sales'.\n"
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert [row["source_month"] for row in rows] == months
    assert rows[month - 1]["net_sales_cad"] == "1200.50"


@pytest.fixture
def toast_sales_file(tmp_path):
    source = tmp_path / "toast-monthly.csv"
    source.write_text(
        'Month,Net Sales,Orders\n'
        'Jan 2025,"$61,210.40",2020\n'
        'Feb-25,"$59,908.25",1987\n'
        '3/31/2025,"$66,419.80",2199\n'
        'Apr 2025,"$69,021.35",2201\n'
        'May-25,"$74,505.70",2541\n'
        '6/30/2025,"$77,628.20",2608\n'
        'Jul 2025,"$81,704.65",2755\n'
        'Aug-25,"$80,306.90",2691\n'
        '9/30/2025,"$74,118.50",2532\n'
        'Oct 2025,"$71,089.10",2350\n'
        'Nov-25,"$69,410.30",2278\n'
        '12/31/2025,"$79,451.85",2675\n',
        encoding="utf-8",
    )
    return source


@pytest.mark.parametrize("options", [
    pytest.param((), id="inferred-headers"),
    pytest.param(("--month-column", "Month", "--sales-column", "Net Sales"), id="mapped-headers"),
])
def test_pos_budget_accepts_toast_monthly_export_without_editing(tmp_path, toast_sales_file, options):
    result = _run_budget(tmp_path, toast_sales_file, options=options)

    assert result.returncode == 0, result.stderr
    assert result.stderr == "Used POS columns 'Month' and 'Net Sales'.\n"
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert [row["source_month"] for row in rows] == [f"2025-{month:02d}" for month in range(1, 13)]
    assert rows[0]["net_sales_cad"] == "61210.40"
    assert sum(int(row["store_budget_cad"]) for row in rows) == BUDGET


def test_pos_budget_compares_toast_monthly_export_with_canada(tmp_path, toast_sales_file):
    result = _run_budget(tmp_path, toast_sales_file, options=("--region", "Canada"))

    assert result.returncode == 0, result.stderr
    assert "Used POS columns 'Month' and 'Net Sales'." in result.stderr
    assert "Used Canada sales from Statistics Canada" in result.stderr
    reader = csv.DictReader(result.stdout.splitlines())
    assert reader.fieldnames == [
        "source_month", "net_sales_cad", "store_share_pct", "benchmark_share_pct",
        "share_gap_pp", "store_budget_cad", "benchmark_budget_cad", "benchmark_region",
    ]
    rows = list(reader)
    assert len(rows) == 12
    assert {row["benchmark_region"] for row in rows} == {"Canada"}
    assert rows[0]["source_month"] == "2025-01"
    assert rows[0]["benchmark_budget_cad"] == "66729"
    for column in ("store_budget_cad", "benchmark_budget_cad"):
        assert sum(int(row[column]) for row in rows) == BUDGET


def test_monthly_pos_budget_can_use_the_latest_complete_regional_year(tmp_path, toast_sales_file):
    options = ("--region", "Prince Edward Island", "--plan-year", "2027", "--details")
    default = _run_budget(tmp_path, toast_sales_file, options=options)
    latest = _run_budget(tmp_path, toast_sales_file, options=(*options, "--prior-year"))

    assert default.returncode == latest.returncode == 0, latest.stderr
    assert "Used Prince Edward Island sales from Statistics Canada (2025)" in latest.stderr
    default_rows = list(csv.DictReader(default.stdout.splitlines()))
    rows = list(csv.DictReader(latest.stdout.splitlines()))
    assert len(rows) == 12
    assert {row["benchmark_source_year"] for row in rows} == {"2025"}
    assert {row["benchmark_region"] for row in rows} == {"Prince Edward Island"}
    assert rows[0]["budget_month"] == "2027-01"
    assert rows[0]["benchmark_budget_cad"] == "52496"
    assert rows[6]["benchmark_budget_cad"] == "125397"
    assert sum(int(row["benchmark_budget_cad"]) for row in rows) == BUDGET
    assert [row["store_budget_cad"] for row in rows] == [row["store_budget_cad"] for row in default_rows]
    assert "benchmark_source_year" not in default_rows[0]


def test_latest_year_benchmark_uses_exact_pos_headers_with_bom_and_crlf(tmp_path):
    source = tmp_path / "export.csv"
    lines = ["Report Month,Net Sales (CAD),month,net_sales_cad,Notes"]
    lines.extend(f'bad,9999,2024-{month:02d},"1,234.50",Caf\u00e9' for month in range(1, 13))
    source.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8-sig"))

    result = _run_budget(tmp_path, source, annual_budget=1, options=("--prior-year", "--plan-year", "2027"))

    assert result.returncode == 0, result.stderr
    assert "Used Ontario sales from Statistics Canada (2025)" in result.stderr
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert len(rows) == 12
    assert rows[0]["budget_month"] == "2027-01"
    assert {row["net_sales_cad"] for row in rows} == {"1234.50"}
    assert {row["benchmark_source_year"] for row in rows} == {"2025"}
    assert rows[0]["store_budget_cad"] == "1"
    assert sum(int(row["ontario_budget_cad"]) for row in rows) == 1


@pytest.mark.parametrize(("sales", "message"), [
    ('2024-01,"1\u202f234,56"', "Use a decimal point"),
    ("2024-01,", "missing amount"),
    ("2024-01,1234.56", "missing months 2024-02"),
])
def test_latest_year_benchmark_rejects_invalid_or_incomplete_store_sales(tmp_path, sales, message):
    source = tmp_path / "incomplete.csv"
    source.write_text(f"month,net_sales_cad\n{sales}\n", encoding="utf-8-sig")

    result = _run_budget(tmp_path, source, options=("--prior-year",))

    assert result.returncode == 1
    assert result.stdout == ""
    assert message in result.stderr


def test_latest_year_benchmark_rejects_a_sales_per_open_day_budget(tmp_path):
    result = _run_budget(tmp_path, ROOT / "examples/pos-sales-days.csv", options=("--prior-year",))

    assert result.returncode == 2
    assert result.stdout == ""
    assert "--prior-year requires monthly sales totals without opening days" in result.stderr


def test_pos_budget_regional_opening_plan_uses_selected_benchmark(tmp_path):
    result = _run_budget(
        tmp_path, ROOT / "examples/pos-trading-days.csv",
        options=("--days-open-column", "Trading Days", "--region", "Canada", "--details"),
    )

    assert result.returncode == 0, result.stderr
    assert "Canada rates use calendar days." in result.stderr
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert rows[1]["status"] == "historical_closed|benchmark_fallback"
    assert rows[1]["benchmark_region"] == "Canada"
    assert rows[1]["benchmark_daily_index"]
    assert sum(int(row["benchmark_budget_cad"]) for row in rows) == BUDGET


def test_pos_budget_prefers_exact_headers_over_aliases(tmp_path):
    source = tmp_path / "with-aliases.csv"
    source.write_text("Month,Net Sales CAD,Net Sales,month,net_sales_cad\n" + "".join(
        f"ignored,ignored,ignored,2025-{month:02d},1000\n" for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source)

    assert result.returncode == 0, result.stderr
    assert result.stderr == "Used POS columns 'month' and 'net_sales_cad'.\n"
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert [row["net_sales_cad"] for row in rows] == ["1000.00"] * 12


def test_pos_budget_rejects_ambiguous_sales_aliases(tmp_path):
    source = tmp_path / "competing-headers.csv"
    source.write_text("Month,Net Sales,Net Sales (CAD)\n" + "".join(
        f"2025-{month:02d},1000,3000\n" for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source)
    selected = _run_budget(tmp_path, source, options=("--sales-column", "Net Sales"))

    assert result.returncode == 1
    assert result.stdout == ""
    for detail in ("line 1", "column 2 ('Net Sales')", "column 3 ('Net Sales (CAD)')",
                   "ambiguous", "--sales-column"):
        assert detail in result.stderr
    assert selected.returncode == 0, selected.stderr
    assert selected.stderr == "Used POS columns 'Month' and 'Net Sales'.\n"
    rows = list(csv.DictReader(selected.stdout.splitlines()))
    assert [row["net_sales_cad"] for row in rows] == ["1000.00"] * 12


def test_pos_budget_rejects_unquoted_grouping_spilling_under_an_empty_header(tmp_path):
    source = tmp_path / "unnamed-trailing-column.csv"
    tail = "".join(f"2024-{month:02d},1000\n" for month in range(2, 13))
    source.write_text("Month,Net Sales,\nJan-24,1,234.50\n" + tail, encoding="utf-8")

    result = _run_budget(tmp_path, source)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "line 2, column 3" in result.stderr
    assert 'quote amounts containing commas, such as "1,234.50"' in result.stderr

    source.write_text('Month,Net Sales,\nJan-24,"1,234.50",\n' + tail, encoding="utf-8")
    corrected = _run_budget(tmp_path, source)
    assert corrected.returncode == 0, corrected.stderr
    assert next(csv.DictReader(corrected.stdout.splitlines()))["net_sales_cad"] == "1234.50"


def test_pos_budget_warns_about_zero_sales_months_without_changing_csv(tmp_path):
    source = tmp_path / "closed-months.csv"
    source.write_text("month,net_sales_cad\n" + "".join(
        f"2025-{month:02d},{0 if month in (2, 11) else 100}\n" for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source)
    assert result.returncode == 0, result.stderr
    assert "2025-02, 2025-11" in result.stderr
    assert "CAD 0" in result.stderr
    assert "Ontario budget" in result.stderr
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert len(rows) == 12
    assert [row["source_month"] for row in rows if row["store_budget_cad"] == "0"] == [
        "2025-02", "2025-11",
    ]
    for column in ("store_budget_cad", "ontario_budget_cad"):
        assert sum(int(row[column]) for row in rows) == BUDGET


@pytest.mark.parametrize(("source_text", "details"), [
    ("month,sales\n2025-01,100\n", ("line 1", "column", "net_sales_cad", "comma-separated")),
    ("Report Month;Net Sales\n2024-01;100,00\n",
     ("line 1, column 1", "semicolon", "comma as the field delimiter", "decimal point")),
    ("\nmonth,Net_sales_cad,NET Sales CAD\n", ("line 2", "column 3", "duplicate header")),
    ("month,net_sales_cad\n\n2025-01\n", ("line 3", "column 2", "net_sales_cad", "header")),
    ("month,net_sales_cad\n2025-01,1,200.50\n", ("line 2", "column 3", "thousands separators")),
    ('month,net_sales_cad\n2025-01,"2,50.00"\n', ("line 2", "column 2", "net_sales_cad")),
    ('Sales Month,Net Sales (CAD)\nJan 2024,"1\u202f234,56"\n',
     ("line 2, column 2 ('Net Sales (CAD)')", "Use a decimal point", "remove any grouping spaces")),
    ("month,net_sales_cad\n2025-01,100\n2025-01,110\n", ("line 3", "column 1", "one row per month")),
    ("month,net_sales_cad\n2025-01,100\n2024-02,110\n", ("line 3", "column 1", "month")),
    ("month,net_sales_cad\n2025-01,100\n", ("line", "column", "2025-02", "Add one row")),
    ("month,net_sales_cad\n2025-01, \n", ("line 2", "column 2", "missing", "0 only for confirmed zero sales")),
    ("month,net_sales_cad\n ,100\n", ("line 2", "column 1", "missing", "YYYY-MM")),
    ("month,net_sales_cad\n2025-02-29T00:00:00.000,100\n", ("line 2", "column 1", "last day")),
    ("month,net_sales_cad\n2/29/2025,100\n", ("line 2", "column 1", "last day")),
    ("month,net_sales_cad\n2025-02-28T12:00:00.000,100\n", ("line 2", "column 1", "midnight")),
    ('month,net_sales_cad\n2025-01,"100\n', ("line 2", "invalid CSV", "Close quoted fields")),
    ('month,net_sales_cad,location\n2025-01,"100" ,Main\n',
     ("line 2", "invalid CSV", "directly after closing quotes")),
    (
        "month,net_sales_cad\n" + "".join(f"2025-{month:02d},0\n" for month in range(1, 13)),
        ("line 1", "column 2", "net_sales_cad", "at least one positive sales month"),
    ),
])
def test_pos_budget_reports_invalid_csv_fields_without_partial_output(tmp_path, source_text, details):
    source = tmp_path / "invalid.csv"
    source.write_bytes(source_text.encode("utf-8"))

    result = _run_budget(tmp_path, source)
    assert result.returncode != 0
    assert result.stdout == ""
    for detail in details:
        assert detail in result.stderr, result.stderr


def test_pos_budget_locates_non_utf8_field_after_multiline_record(tmp_path):
    source = tmp_path / "legacy-export.csv"
    source.write_bytes(
        b'month,net_sales_cad,location\r\n2025-01,100,"Main\r\nstreet"\r\n'
        b'2025-02,100,Caf\xe9\r\n'
    )

    result = _run_budget(tmp_path, source)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "line 4, column 3" in result.stderr
    assert "Re-export as UTF-8 CSV" in result.stderr


def test_pos_budget_identifies_a_utf16_export_without_a_bom(tmp_path):
    source = tmp_path / "windows-export.csv"
    source.write_bytes("Report Month,Net Sales\r\nJan 2024,1234.50\r\n".encode("utf-16-le"))

    result = _run_budget(tmp_path, source)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "line 1, column 1" in result.stderr
    assert "NUL byte" in result.stderr
    assert "Re-export as UTF-8 CSV" in result.stderr


@pytest.mark.parametrize("target", [0, 10**18 + 1])
def test_pos_budget_preserves_exact_sales_with_one_positive_month(tmp_path, target):
    source = tmp_path / "single-month-of-sales.csv"
    source.write_text("month,net_sales_cad\n9999-01,9999999999999999999.99\n" + "".join(
        f"9999-{month:02d},0\n" for month in range(2, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source, annual_budget=target)
    assert result.returncode == 0, result.stderr
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert len(rows) == 12
    assert rows[0]["net_sales_cad"] == "9999999999999999999.99"
    assert rows[0]["store_share_pct"] == "100.0000"
    assert [int(row["store_budget_cad"]) for row in rows] == [target] + [0] * 11
    assert sum(int(row["ontario_budget_cad"]) for row in rows) == target


def test_pos_budget_reports_an_amount_above_the_python_digit_limit(tmp_path):
    limit = getattr(sys, "get_int_max_str_digits", lambda: 0)()
    if not limit or limit >= csv.field_size_limit():
        pytest.skip("Python's integer digit limit is disabled or exceeds the CSV field limit")
    source = tmp_path / "overlong-amount.csv"
    source.write_text("month,net_sales_cad\n2025-01," + "9" * (limit + 1) + "\n", encoding="utf-8")

    result = _run_budget(tmp_path, source)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "line 2, column 2 ('net_sales_cad')" in result.stderr
    assert "amount has too many digits" in result.stderr


def test_pos_budget_breaks_whole_dollar_ties_by_month(tmp_path):
    source = tmp_path / "flat.csv"
    source.write_text("month,net_sales_cad\n" + "".join(
        f"2025-{month:02d},100\n" for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source, annual_budget=13)
    assert result.returncode == 0, result.stderr
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert [int(row["store_budget_cad"]) for row in rows] == [2] + [1] * 11


def test_pos_budget_maps_dirty_export_headers_without_days(tmp_path):
    source = tmp_path / "monthly-export.csv"
    lines = ["", " Location , Net SALEs , REPORT Month ", ", ,", 'Downtown,"$1,200.50",2025-01']
    lines.extend(f"Downtown,1050,2025-{month:02d}" for month in range(2, 13))
    source.write_bytes(("\ufeff" + "\r\n".join(lines) + "\r\n").encode("utf-8"))

    result = _run_budget(tmp_path, source, options=(
        "--month-column", "report month", "--sales-column", "net sales",
    ))
    assert result.returncode == 0, result.stderr
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert len(rows) == 12
    january = rows[0]
    assert january["source_month"] == "2025-01"
    assert january["net_sales_cad"] == "1200.50"


def test_pos_budget_header_mapping_preserves_output(tmp_path):
    original = _run_budget(tmp_path, EXAMPLE)
    mapped = _run_budget(tmp_path, EXAMPLE, options=("--month-column", "month"))

    assert original.returncode == mapped.returncode == 0, (original.stderr, mapped.stderr)
    assert mapped.stdout == original.stdout
    assert mapped.stderr == original.stderr


@pytest.mark.parametrize(("option", "first", "second"), [
    ("--sales-column", "net_sales_cad", "gross_sales"),
    ("--month-column", "report_month", "month"),
    ("--days-open-column", "trading_days", "days_open"),
    ("--series", "full_service", "limited_service"),
    ("--annual-budget-cad", "960000", "840000"),
    ("--plan-year", "2027", "2026"),
    ("--planned-days", "original-plan.csv", "updated-plan.csv"),
])
def test_pos_budget_rejects_conflicting_option_values(tmp_path, option, first, second):
    source = tmp_path / "conflict.csv"
    source.write_text(
        "month,report_month,net_sales_cad,gross_sales,days_open,trading_days\n"
        "2025-01,2025-01,70000,125000,25,24\n" + "".join(
            f"2025-{month:02d},2025-{month:02d},80000,85000,25,24\n" for month in range(2, 13)
        ), encoding="utf-8",
    )
    for plan in ("original-plan.csv", "updated-plan.csv"):
        (tmp_path / plan).write_text("month,planned_days\n" + "".join(
            f"2026-{month:02d},25\n" for month in range(1, 13)
        ), encoding="utf-8")

    result = _run_budget(tmp_path, source.name, options=(f"{option}={first}", option, second))

    assert result.returncode == 2, result.stderr
    assert result.stdout == ""
    error = result.stderr.splitlines()[-1]
    for detail in (source.name, option, first, second, "conflicting values", "Keep one value"):
        assert detail in error, result.stderr


@pytest.mark.parametrize(("flag", "first", "second", "first_column", "second_column"), [
    ("--month-column", "Month", "MONTH", 1, 2),
    ("--sales-column", "Net Sales", "NET SALES", 3, 4),
])
def test_pos_budget_rejects_repeated_mappings_to_distinct_exact_headers(
    tmp_path, flag, first, second, first_column, second_column,
):
    source = tmp_path / "two-exports.csv"
    source.write_text("Month,MONTH,Net Sales,NET SALES\n" + "".join(
        f"2023-{month:02d},2024-{month:02d},{1000 if month == 1 else 2000},9000\n"
        for month in range(1, 13)
    ), encoding="utf-8")
    if flag == "--month-column":
        other_flag, other_header = "--sales-column", "Net Sales"
    else:
        other_flag, other_header = "--month-column", "Month"

    result = _run_budget(tmp_path, source, options=(other_flag, other_header, flag, first, flag, second))

    assert result.returncode != 0
    assert result.stdout == ""
    for detail in ("line 1", f"column {first_column} ({first!r})", f"column {second_column} ({second!r})",
                   f"conflicting values for {flag}", "Keep one value"):
        assert detail in result.stderr


def test_pos_budget_preserves_output_with_repeated_equivalent_options(tmp_path):
    options = ("--month-column", "month", "--sales-column", "net_sales_cad", "--plan-year", "2027")
    original = _run_budget(tmp_path, EXAMPLE, options=options)
    repeated = _run_budget(tmp_path, EXAMPLE, options=(
        *options, "--month-col=MONTH", "--sales-col=NET SALES CAD", "--plan-year=2027",
        "--series=full_service", "--annual-budget-cad=0960000",
    ))

    assert original.returncode == repeated.returncode == 0, (original.stderr, repeated.stderr)
    assert repeated.stdout == original.stdout
    assert repeated.stderr == original.stderr


def test_pos_budget_labels_monthly_budget_with_explicit_plan_year(tmp_path):
    original = _run_budget(tmp_path, EXAMPLE)
    result = _run_budget(tmp_path, EXAMPLE, options=("--plan-year", "2027"))

    assert result.returncode == 0, result.stderr
    original_rows = list(csv.reader(original.stdout.splitlines()))
    plan_rows = list(csv.reader(result.stdout.splitlines()))
    assert [row[:7] for row in plan_rows] == original_rows
    assert plan_rows[0][7:] == ["budget_month", "series", "budget_gap_cad", "basis"]
    assert plan_rows[1][7:] == ["2027-01", "full_service", "-5756", "monthly_sales"]
    assert [row[7] for row in plan_rows[1:]] == [f"2027-{month:02d}" for month in range(1, 13)]


def _independent_ontario_daily_rates(series="full_service"):
    monthly_sales = {}
    with SNAPSHOT.open(encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            if record["series"] == series:
                year, month = map(int, record["reference_month"].split("-"))
                monthly_sales.setdefault(year, {})[month] = int(record["receipts_cad_thousands"])

    scaled_rates = [[] for _ in range(12)]
    for year, sales in monthly_sales.items():
        month_lengths = [monthrange(year, month)[1] for month in range(1, 13)]
        yearly_daily_mean = Fraction(sum(sales.values()), sum(month_lengths))
        for month, month_length in enumerate(month_lengths, start=1):
            scaled_rates[month - 1].append(Fraction(sales[month], month_length) / yearly_daily_mean)
    return [sum(sorted(month_rates)[1:3]) / 2 for month_rates in scaled_rates]


def test_pos_budget_day_plan_matches_independent_rates_and_whole_dollar_allocation(tmp_path):
    sales = [Decimal(value) for value in (
        "15000.60", "0", "39500", "43000.50", "51000", "53900",
        "61801", "58999", "47000", "45900", "0", "56000",
    )]
    actual_days = [20, 0, 25, 26, 27, 28, 30, 29, 25, 24, 0, 25]
    planned_days = [22, 29, 26, 26, 27, 28, 27, 26, 24, 0, 0, 24]
    source = tmp_path / "receipts.csv"
    source.write_text("month,net_sales_cad, Trading Days \n" + "".join(
        f'2023-{month:02d},"{amount:,.2f}",{days}\n'
        for month, (amount, days) in enumerate(zip(sales, actual_days), start=1)
    ), encoding="utf-8")
    plan = tmp_path / "schedule.csv"
    plan_lines = [" PLANNED Days , Branch , Month ", ""] + [
        f"{days},Downtown,2024-{month:02d}" for month, days in enumerate(planned_days, start=1)
    ]
    plan.write_bytes(("\ufeff" + "\r\n".join(plan_lines) + "\r\n").encode("utf-8"))

    options = ("--days-open-column", "trading days", "--planned-days", str(plan))
    result = _run_budget(tmp_path, source, options=options)
    detail = _run_budget(tmp_path, source, options=(*options, "--details"))
    assert result.returncode == detail.returncode == 0, (result.stderr, detail.stderr)
    assert "sales per open day" in result.stderr
    assert "calendar days" in detail.stderr
    assert detail.stdout == result.stdout
    assert len(detail.stderr.splitlines()) > len(result.stderr.splitlines())
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert len(rows) == 12

    province_rates = _independent_ontario_daily_rates()
    expected_on_historical_schedule = sum(rate * days for rate, days in zip(province_rates, actual_days))
    province_scale = Fraction(sum(sales)) / expected_on_historical_schedule
    store_rates = [
        Fraction(amount) / days if days else province_rate * province_scale
        for amount, days, province_rate in zip(sales, actual_days, province_rates)
    ]
    for rates, column in ((store_rates, "store_budget_cad"), (province_rates, "ontario_budget_cad")):
        quotas = [rate * days for rate, days in zip(rates, planned_days)]
        expected = _min_error_allocation([quota / sum(quotas) for quota in quotas], BUDGET)
        assert [int(row[column]) for row in rows] == expected
        assert sum(int(row[column]) for row in rows) == BUDGET

    assert [row["budget_month"] for row in rows] == [f"2024-{month:02d}" for month in range(1, 13)]
    assert [int(row["days_open"]) for row in rows] == actual_days
    assert [int(row["planned_days"]) for row in rows] == planned_days
    assert rows[0]["basis"] == "sales_per_open_day"
    assert Decimal(rows[0]["store_sales_per_open_day_cad"]) == Decimal("750.03")
    for row in rows:
        assert int(row["budget_gap_cad"]) == int(row["store_budget_cad"]) - int(row["ontario_budget_cad"])
    for rates, column in ((store_rates, "store_daily_index"), (province_rates, "ontario_daily_index")):
        mean_rate = sum(rate * days for rate, days in zip(rates, actual_days)) / sum(actual_days)
        expected_january = 100 * float(rates[0] / mean_rate)
        assert float(rows[0][column]) == pytest.approx(expected_january, abs=0.005)

    february, october, november = rows[1], rows[9], rows[10]
    assert february["status"] == "historical_closed|ontario_fallback"
    assert february["store_sales_per_open_day_cad"] == february["store_daily_index"] == ""
    assert float(february["budget_basis_cad_per_day"]) == pytest.approx(float(store_rates[1]), abs=0.005)
    assert int(february["store_budget_cad"]) > 0
    assert october["status"] == "planned_closed"
    assert november["status"] == "historical_closed|planned_closed"
    for row in (october, november):
        assert row["store_budget_cad"] == row["ontario_budget_cad"] == "0"


@pytest.mark.parametrize("inline", [False, True], ids=["repeat-schedule", "inline-plan"])
def test_pos_budget_autodetects_day_columns(tmp_path, inline):
    source = tmp_path / "sales.csv"
    header = "month,net_sales_cad, DAYS Open " + (", Planned Days " if inline else "")
    source.write_text(header + "\n" + "".join(
        f"2023-{month:02d},1000,15" + (",29" if inline else "") + "\n"
        for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source)
    assert result.returncode == 0, result.stderr
    february = list(csv.DictReader(result.stdout.splitlines()))[1]
    assert february["budget_month"] == ("2024-02" if inline else "2023-02")
    assert february["days_open"] == "15"
    assert february["planned_days"] == ("29" if inline else "15")


def test_pos_budget_validates_inline_days_in_explicit_plan_year(tmp_path):
    source = tmp_path / "sales.csv"
    source.write_text("month,net_sales_cad,days_open,planned_days\n" + "".join(
        f"2025-{month:02d},100,15,29\n" for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source, options=("--plan-year", "2028"))

    assert result.returncode == 0, result.stderr
    february = list(csv.DictReader(result.stdout.splitlines()))[1]
    assert february["budget_month"] == "2028-02"
    assert february["planned_days"] == "29"
    assert february["status"] == "open"


def test_pos_budget_reports_reused_day_count_that_does_not_fit_plan_year(tmp_path):
    source = tmp_path / "sales.csv"
    source.write_text("month,net_sales_cad,days_open\n" + "".join(
        f"2024-{month:02d},100,29\n" for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source, options=("--plan-year", "2027"))

    assert result.returncode == 1
    assert result.stdout == ""
    for detail in (str(source), "line 3, column 3 ('days_open')", "2027-02", "--planned-days"):
        assert detail in result.stderr


def test_pos_budget_reports_year_mismatch_in_external_plan(tmp_path):
    source = tmp_path / "sales.csv"
    source.write_text("month,net_sales_cad,days_open\n" + "".join(
        f"2025-{month:02d},100,15\n" for month in range(1, 13)
    ), encoding="utf-8")
    plan = tmp_path / "plan.csv"
    plan.write_text("month,planned_days\n" + "".join(
        f"2026-{month:02d},20\n" for month in range(1, 13)
    ), encoding="utf-8")

    options = ("--planned-days", str(plan), "--plan-year")
    matches = _run_budget(tmp_path, source, options=(*options, "2026"))
    mismatch = _run_budget(tmp_path, source, options=(*options, "2027"))

    assert matches.returncode == 0, matches.stderr
    assert mismatch.returncode == 1
    assert mismatch.stdout == ""
    for detail in (str(plan), "line 2, column 1 ('month')", "2026-01", "--plan-year 2026"):
        assert detail in mismatch.stderr


@pytest.mark.parametrize(("source_row", "column", "field", "hint"), [
    ("2025-02,100,,20", 3, "days_open", "enter"),
    ("2025-02,100,twenty,20", 3, "days_open", "whole number"),
    ("2025-02,100,29,20", 3, "days_open", "28"),
    ("2025-02,100,0,20", 3, "days_open", "sales"),
    ("2025-02,100,20,29", 4, "planned_days", "28"),
    ("2025-02,100,20,", 4, "planned_days", "enter"),
])
def test_pos_budget_day_errors_include_source_line_column_and_fix(tmp_path, source_row, column, field, hint):
    source = tmp_path / "bad-schedule.csv"
    source.write_text(f"month,net_sales_cad,days_open,planned_days\n\n{source_row}\n", encoding="utf-8")

    result = _run_budget(tmp_path, source)
    assert result.returncode == 1
    assert result.stdout == ""
    assert f"{source}:" in result.stderr
    assert f"line 3, column {column} ('{field}')" in result.stderr
    assert hint in result.stderr.casefold()


def test_pos_budget_reports_bad_day_in_external_plan(tmp_path):
    source = tmp_path / "sales.csv"
    source.write_text("month,net_sales_cad,days_open\n" + "".join(
        f"2025-{month:02d},100,15\n" for month in range(1, 13)
    ), encoding="utf-8")
    plan = tmp_path / "plan.csv"
    plan.write_bytes(b"\xef\xbb\xbfmonth,planned_days\r\n2026-01,21\r\n\r\n2026-02,29\r\n")

    result = _run_budget(tmp_path, source, options=("--planned-days", str(plan)))
    assert result.returncode == 1
    assert result.stdout == ""
    assert f"{plan}:" in result.stderr
    assert "line 4, column 2 ('planned_days')" in result.stderr
    assert "28" in result.stderr


def test_pos_budget_reports_missing_mapped_sales_header(tmp_path):
    source = tmp_path / "sales.csv"
    source.write_text("\nMonth,Total Sales\n2025-01,123\n", encoding="utf-8")

    result = _run_budget(tmp_path, source, options=("--sales-column", "Net Sales"))
    assert result.returncode == 1
    assert result.stdout == ""
    for detail in (str(source), "line 2", "column", "net sales", "--sales-column"):
        assert detail.casefold() in result.stderr.casefold()


@pytest.mark.parametrize("days_open", [False, True], ids=["missing-actual-days", "ambiguous-plan"])
def test_pos_budget_rejects_incomplete_or_ambiguous_plan_configuration(tmp_path, days_open):
    source = tmp_path / "sales.csv"
    header = "month,net_sales_cad,planned_days" + (",days_open" if days_open else "")
    source.write_text(header + "\n" + "".join(
        f"2025-{month:02d},1000,20" + (",15" if days_open else "") + "\n"
        for month in range(1, 13)
    ), encoding="utf-8")
    plan = tmp_path / "plan.csv"
    plan.write_text("month,planned_days\n" + "".join(
        f"2026-{month:02d},25\n" for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source, options=("--planned-days", str(plan)))
    assert result.returncode == 1
    assert result.stdout == ""
    assert str(source) in result.stderr
    assert ("planned_days" if days_open else "days_open") in result.stderr


def _run_location_budget(directory, source=LOCATION_SALES, plan=LOCATION_PLAN, options=()):
    return subprocess.run(
        [sys.executable, "-m", "data_report.pos_budget", str(source),
         "--location-plan", str(plan), *options],
        cwd=directory, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8"),
        capture_output=True, encoding="utf-8", timeout=15,
    )


def test_power_query_examples_join_to_the_budget_input(tmp_path):
    # Check the documented left join without depending on an Excel installation.
    with (ROOT / "examples/daily-pos-export.csv").open(encoding="utf-8-sig", newline="") as stream:
        raw = csv.reader(stream)
        assert [" ".join(header.lower().split()) for header in next(raw)] == [
            "date", "location id", "net sales", "net orders",
        ]
        sales = {}
        for day, store, amount, orders in (row for row in raw if row):
            parsed = datetime.strptime(day, "%m/%d/%Y").date() if "/" in day else date.fromisoformat(day)
            key = parsed.isoformat(), store
            assert key not in sales
            assert int(orders) >= 0
            sales[key] = amount

    with (ROOT / "examples/trading-day-ledger.csv").open(encoding="utf-8-sig", newline="") as stream:
        ready = []
        for row in csv.DictReader(stream):
            key = row["Date"], row["Location ID"]
            if row["Status"] == "Open":
                ready.append((*key, sales.pop(key), "1"))
            else:
                assert row["Status"] == "Closed" and key not in sales
                ready.append((*key, "0.00", "0"))
    assert not sales

    columns = ("Business Date", "Location", "Net Sales (CAD)", "Trading Day")
    with LOCATION_SALES.open(encoding="utf-8-sig", newline="") as stream:
        assert ready == [tuple(row[column] for column in columns) for row in csv.DictReader(stream)]

    source = tmp_path / "pos-ready.csv"
    with source.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(ready)
    result = _run_location_budget(tmp_path, source)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0] == (
        "Split CAD 1,875,000 across 12 months for 2 stores using sales per open day."
    )


def test_power_query_month_close_example_matches_the_files(tmp_path):
    guide = (ROOT / "docs/pos-power-query.md").read_text(encoding="utf-8")
    example = guide.split("## Build a month-close table\n", 1)[1]
    command = shlex.split(example.split("```sh\n", 1)[1].split("```", 1)[0])
    revised = tmp_path / "month-close-revised.csv"
    assert command[-2:] == ["--output", "output/month-close-revised.csv"]
    subprocess.run([sys.executable, *command[1:-1], str(revised)], cwd=ROOT,
                   env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                   capture_output=True, encoding="utf-8", check=True, timeout=15)

    # Recompute the documented group and joins without an Excel installation.
    actual = {}
    with (ROOT / "examples/month-close-actuals.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream)
        assert [" ".join(header.lower().split()) for header in next(rows)] == [
            "date", "location id", "net sales", "net orders",
        ]
        for day, store, amount, orders in (row for row in rows if row):
            parsed = datetime.strptime(day, "%m/%d/%Y").date() if "/" in day else date.fromisoformat(day)
            assert (parsed.year, parsed.month) == (2027, 1)
            assert int(orders) > 0
            actual[store] = actual.get(store, Decimal(0)) + Decimal(amount.replace(",", ""))

    def budget_by_store_month(path):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            return {(row["Store ID"], row["Budget month"]): int(row["Store budget (CAD)"])
                    for row in csv.DictReader(stream)}

    with (ROOT / "examples/month-close-stores.csv").open(encoding="utf-8-sig", newline="") as stream:
        roster = {row["Store ID"]: row["Store name"] for row in csv.DictReader(stream)}
    approved = budget_by_store_month(ROOT / "examples/location-budget-original.csv")
    adjusted = budget_by_store_month(revised)
    assert set(actual) == set(roster) == {store for store, month in approved if month == "2027-01"}
    assert len(adjusted) == 24

    table = []
    for store, sales in sorted(actual.items()):
        closed_budget = approved[store, "2027-01"]
        assert adjusted[store, "2027-01"] == closed_budget
        next_month = store, "2027-02"
        table.append(f"| {store} | {roster[store]} | {sales:,.2f} | {closed_budget:,} | "
                     f"{sales - closed_budget:,.2f} | {approved[next_month]:,} | {adjusted[next_month]:,} |")
    assert [line for line in example.splitlines() if line.startswith("| NL-")] == table
    assert sum(actual.values()) - sum(approved[store, "2027-01"] for store in actual) == Decimal("61.71")


def test_location_budget_matches_independent_calculation_and_annual_check(tmp_path):
    months = range(1, 13)
    stores = {
        "00107": ("full_service", "Full service", 540_000, [27, 16, 0, 26, 27, 28, 27, 26, 24, 25, 28, 26]),
        "Café|02": ("limited_service", "Limited service", 320_000, [25, 28, 28, 26, 29, 27, 26, 28, 27, 26, 28, 30]),
    }
    source, plan = tmp_path / "daily.csv", tmp_path / "schedule.csv"
    daily_rows = [[" Net SALES (CAD) ", "store ID", "Business  DATE", " Trading DAY ", "Net Orders"], []]
    plan_rows = [["Location ", "Budget MONTH ", "Planned open DAYS", " Annual TARGET (CAD)", "Restaurant format"]]
    history = {}
    for index, (key, (series, _, target, planned)) in enumerate(stores.items()):
        daily_amounts = [
            (0, 0) if index == 0 and month == 2 else (125_050 + 173 * month + 1000 * index, 99_900 + 47 * month)
            for month in months
        ]
        history[key] = daily_amounts
        for month in reversed(months):
            first_day = f"2025-{month:02d}-01" if index == 0 else f"{month}/1/2025"
            for day, cents in zip((first_day, f"2025/{month}/2"), daily_amounts[month - 1]):
                amount = f"{Decimal(cents) / 100:,.2f}"
                daily_rows.append([amount, key, day, int(cents > 0), 43 if cents else 0])
            plan_month = f"2027-{month:02d}" if index == 0 else f"{month}/1/2027"
            plan_rows.append([key, plan_month, planned[month - 1], f"{target:,}", series])
    for path, rows in ((source, daily_rows), (plan, plan_rows)):
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows(rows)

    result = _run_location_budget(tmp_path, source, plan, options=("--details",))
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "Split CAD 860,000 across 12 months for 2 stores using sales per open day.",
        f"Open {Path('output/location-budget.csv')}.",
        f"Open {Path('output/location-budget-annual.csv')}.",
    ]
    assert "Reopened months use Ontario rates" in result.stderr
    output = tmp_path / "output/location-budget.csv"
    annual_output = tmp_path / "output/location-budget-annual.csv"
    assert output.read_bytes().startswith(b"\xef\xbb\xbf")
    assert annual_output.read_bytes().startswith(b"\xef\xbb\xbf")
    with output.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    with annual_output.open(encoding="utf-8-sig", newline="") as stream:
        annual_rows = list(csv.reader(stream))
    assert rows[0] == [
        "Store ID", "Budget month", "Planned open days", "Store budget (CAD)", "Ontario budget (CAD)",
        "Store minus Ontario (CAD)", "Restaurant format", "Sales history month", "Historical open days",
        "Budget basis",
    ]
    assert annual_rows[0] == ["Store ID", "Annual target (CAD)", "Store budget (CAD)", "Ontario budget (CAD)"]
    assert len(rows) == 25
    assert len(annual_rows) == 3
    for index, (key, (series, name, target, planned)) in enumerate(stores.items()):
        sales = [sum(amounts) for amounts in history[key]]
        actual_days = [sum(cents > 0 for cents in amounts) for amounts in history[key]]
        ontario_rates = _independent_ontario_daily_rates(series)
        scale = Fraction(sum(sales)) / sum(rate * days for rate, days in zip(ontario_rates, actual_days))
        store_rates = [Fraction(cents, days) if days else scale * rate
                       for cents, days, rate in zip(sales, actual_days, ontario_rates)]
        expected = []
        for rates in (store_rates, ontario_rates):
            weights = [rate * days for rate, days in zip(rates, planned)]
            expected.append(_min_error_allocation([weight / sum(weights) for weight in weights], target))

        store_rows = rows[1 + 12 * index:13 + 12 * index]
        for month, row in enumerate(store_rows, start=1):
            position = month - 1
            store_amount, ontario_amount = (allocation[position] for allocation in expected)
            basis = {
                ("00107", 2): "Ontario rate for reopening",
                ("00107", 3): "Closed in plan",
            }.get((key, month), "Store sales per open day")
            assert row == [key, f"2027-{month:02d}", str(planned[position]),
                           str(store_amount), str(ontario_amount), str(store_amount - ontario_amount),
                           name, f"2025-{month:02d}", str(actual_days[position]), basis]
        store_total, ontario_total, difference = [
            sum(int(row[column]) for row in store_rows) for column in (3, 4, 5)
        ]
        assert (store_total, ontario_total, difference) == (target, target, 0)
        assert annual_rows[index + 1] == [key, str(target), str(store_total), str(ontario_total)]

    custom = tmp_path / "separate plan" / "budget.csv"
    custom_annual = custom.with_name("budget-annual.csv")
    result = _run_location_budget(tmp_path, source, plan, options=("--output", str(custom)))
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[1:] == [f"Open {custom}.", f"Open {custom_annual}."]
    assert custom.read_bytes() == output.read_bytes()
    assert custom_annual.read_bytes() == annual_output.read_bytes()


def test_location_budget_accepts_open_closed_daily_export(tmp_path):
    source = tmp_path / "daily-status.csv"
    with LOCATION_SALES.open(encoding="utf-8-sig", newline="") as original:
        header, *rows = csv.reader(original)
    with source.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([*header[:-1], "Open/Closed"])
        status = {"1": "Open", "0": "Closed"}
        writer.writerows([*row[:-1], status[row[-1]]] for row in rows if row)

    result = _run_location_budget(tmp_path, source)

    assert result.returncode == 0, result.stderr
    outputs = [tmp_path / "output" / name for name in ("location-budget.csv", "location-budget-annual.csv")]
    budgets = [output.read_bytes() for output in outputs]
    reference = _run_location_budget(tmp_path, LOCATION_SALES)
    assert reference.returncode == 0, reference.stderr
    assert [output.read_bytes() for output in outputs] == budgets


@pytest.mark.parametrize("amount", ['"1\u202f200,25"', "", "1200,1"], ids=[
    "localized-amount", "blank-amount", "unquoted-decimal",
])
def test_open_closed_daily_export_rejects_malformed_amounts(tmp_path, amount):
    source = tmp_path / "daily-status.csv"
    with LOCATION_SALES.open(encoding="utf-8-sig", newline="") as original:
        header, *rows = csv.reader(original)
    status = {"1": "Open", "0": "Closed"}
    with source.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([*header[:3], "Open/Closed", "Net Orders", ""])
        stream.write(f"2025-01-01,NL-017,{amount},Open,59\r\n")
        writer.writerows([*row[:3], status[row[-1]], row[3]] for row in rows[1:] if row)

    result = _run_location_budget(tmp_path, source)

    assert result.returncode == 1
    assert result.stdout == ""
    expected = {
        '"1\u202f200,25"': "Use a decimal point",
        "": "missing amount",
        "1200,1": "line 2, column 6: value under an empty header",
    }
    assert expected[amount] in result.stderr
    assert not (tmp_path / "output").exists()


def test_location_budget_keeps_trading_day_priority_with_bom_and_conflicting_alias(tmp_path):
    source = tmp_path / "daily-status.csv"
    with LOCATION_SALES.open(encoding="utf-8-sig", newline="") as original:
        header, *rows = csv.reader(original)
    with source.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([*header, "Open/Closed", "Notes"])
        writer.writerows([*row, "Closed" if row[-1] == "1" else "Open", "Caf\u00e9"] for row in rows if row)
    result = _run_location_budget(tmp_path, source)
    assert result.returncode == 0, result.stderr
    output = tmp_path / "output/location-budget.csv"
    actual = output.read_bytes()

    result = _run_location_budget(tmp_path, LOCATION_SALES)

    assert result.returncode == 0, result.stderr
    assert output.read_bytes() == actual


@pytest.mark.parametrize(("state", "expected"), [
    ("", "Enter Open, Closed, 1, or 0."),
    ("Open", "is missing 2025-02"),
])
def test_open_closed_daily_export_checks_blank_status_and_short_history(tmp_path, state, expected):
    source = tmp_path / "one-row.csv"
    source.write_text(f"Date,Location ID,Net Sales (CAD),Open/Closed\n2025-01-01,NL-017,100,{state}\n", encoding="utf-8")

    result = _run_location_budget(tmp_path, source)

    assert result.returncode == 1
    assert expected in result.stderr
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize(("record", "detail", "hint"), [
    ("2/29/2025,00107,1200,1", "column 1 ('Business Date')", "Enter a valid date"),
    ("2025/1/1,00107,1200,1", "column 1 ('Business Date')", "Export one row per store and date"),
    ("1/2/2025,00107,1200,0", "column 4 ('Trading Day')", "Correct sales or enter 1"),
    ('1/2/2025,00107,"1,20.50",1', "column 3 ('Net Sales (CAD)')", "nonnegative CAD amount"),
])
def test_location_budget_diagnoses_invalid_daily_row(tmp_path, record, detail, hint):
    source = tmp_path / "invalid daily.csv"
    source.write_text(
        f"Business Date,Location,Net Sales (CAD),Trading Day\n2025-01-01,00107,100,1\n\n{record}\n",
        encoding="utf-8",
    )
    result = _run_location_budget(tmp_path, source)
    assert result.returncode == 1
    assert result.stdout == ""
    assert not (tmp_path / "output").exists()
    for message in (str(source), "line 4", detail, hint):
        assert message in result.stderr


@pytest.mark.parametrize(("column", "value", "hint"), [
    (0, "UNKNOWN", "Match a store ID in the POS file"),
    (1, "2027-11", "Keep one row per store and month"),
    (2, "32", "Enter a whole number from 0 to 31"),
    (3, "1.25", "whole CAD dollars"),
    (3, "1", "use the same annual target"),
    (4, "full_service", "use the same restaurant format"),
])
def test_location_budget_keeps_existing_output_on_plan_error(tmp_path, column, value, hint):
    plan = tmp_path / "invalid plan.csv"
    with LOCATION_PLAN.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    rows[-1][column] = value
    with plan.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)
    output = tmp_path / "budget.csv"
    annual_output = tmp_path / "budget-annual.csv"
    original = b"previous budget\r\n"
    original_annual = b"previous annual budget\r\n"
    output.write_bytes(original)
    annual_output.write_bytes(original_annual)

    result = _run_location_budget(tmp_path, plan=plan, options=("--output", str(output)))

    assert result.returncode == 1
    assert result.stdout == ""
    assert output.read_bytes() == original
    assert annual_output.read_bytes() == original_annual
    for message in (str(plan), f"line {len(rows)}, column {column + 1} ({rows[0][column]!r})", hint):
        assert message in result.stderr


@pytest.mark.parametrize(("options", "hint"), [
    (("--series", "limited_service"), "Remove it with --location-plan"),
    (("--output", "location-budget.xlsx"), "use a .csv file"),
    (("--output", "location-budget.md"), "use a .csv file"),
    (("--output", "first.csv", "--output", "second.csv"), "conflicting values for --output"),
])
def test_location_budget_rejects_invalid_option_combinations(tmp_path, options, hint):
    result = _run_location_budget(tmp_path, options=options)
    assert result.returncode == 2
    assert result.stdout == ""
    assert hint in result.stderr
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("input_name", ["budget.csv", "budget-annual.csv"])
def test_location_budget_rejects_an_output_that_would_replace_input(tmp_path, input_name):
    source = tmp_path / input_name
    original = LOCATION_SALES.read_bytes()
    source.write_bytes(original)
    output = tmp_path / "budget.csv"
    result = _run_location_budget(tmp_path, source, options=("--output", str(output)))
    assert result.returncode == 1
    assert result.stdout == ""
    assert "output would replace an input file" in result.stderr
    assert source.read_bytes() == original
    assert list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize("existing_budget", [False, True])
def test_location_budget_preserves_both_files_when_monthly_replace_fails(
    tmp_path, monkeypatch, capsys, existing_budget,
):
    monthly = tmp_path / "budget.csv"
    annual = tmp_path / "budget-annual.csv"
    if existing_budget:
        monthly.write_bytes(b"previous monthly budget")
        annual.write_bytes(b"previous annual budget")

    replace = Path.replace

    def fail_monthly_replace(path, destination):
        if destination == monthly:
            raise PermissionError("Monthly file is open in another application.")
        return replace(path, destination)

    monkeypatch.setattr(Path, "replace", fail_monthly_replace)
    assert pos_budget.main([
        str(LOCATION_SALES), "--location-plan", str(LOCATION_PLAN), "--output", str(monthly),
    ]) == 1
    result = capsys.readouterr()
    assert result.out == ""
    assert "Monthly file is open" in result.err
    if existing_budget:
        assert monthly.read_bytes() == b"previous monthly budget"
        assert annual.read_bytes() == b"previous annual budget"
    else:
        assert not list(tmp_path.iterdir())
