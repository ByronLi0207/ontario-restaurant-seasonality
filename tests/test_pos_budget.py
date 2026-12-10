import csv
import os
import subprocess
import sys
from calendar import monthrange
from decimal import Decimal
from fractions import Fraction
from itertools import combinations
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/pos-monthly-sales.csv"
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
        env=dict(os.environ, PYTHONPATH=str(ROOT)),
        capture_output=True,
        text=True,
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
    ("\nmonth,Net_sales_cad,NET Sales CAD\n", ("line 2", "column 3", "duplicate header")),
    ("month,net_sales_cad\n\n2025-01\n", ("line 3", "column 2", "net_sales_cad", "header")),
    ("month,net_sales_cad\n2025-01,1,200.50\n", ("line 2", "column 3", "thousands separators")),
    ('month,net_sales_cad\n2025-01,"2,50.00"\n', ("line 2", "column 2", "net_sales_cad")),
    ("month,net_sales_cad\n2025-01,100\n2025-01,110\n", ("line 3", "column 1", "one row per month")),
    ("month,net_sales_cad\n2025-01,100\n2024-02,110\n", ("line 3", "column 1", "month")),
    ("month,net_sales_cad\n2025-01,100\n", ("line", "column", "2025-02", "Add one row")),
    ("month,net_sales_cad\n2025-01, \n", ("line 2", "column 2", "missing", "0 if closed")),
    ("month,net_sales_cad\n ,100\n", ("line 2", "column 1", "missing", "YYYY-MM")),
    ("month,net_sales_cad\n2025-02-29T00:00:00.000,100\n", ("line 2", "column 1", "last day")),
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


def _independent_ontario_daily_rates():
    monthly_sales = {}
    with SNAPSHOT.open(encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            if record["series"] == "full_service":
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
