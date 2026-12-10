import csv
import os
import subprocess
import sys
from decimal import Decimal
from fractions import Fraction
from itertools import combinations
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/pos-monthly-sales.csv"
SNAPSHOT = ROOT / "data/ontario_restaurant_sales_2022_2025.csv"
BUDGET = 960_000


def _run_budget(directory, source, series="full_service", annual_budget=BUDGET):
    return subprocess.run(
        [
            sys.executable, "-m", "data_report.pos_budget", str(source),
            "--series", series, "--annual-budget-cad", str(annual_budget),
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


def test_pos_budget_reads_export_with_bom_crlf_grouping_and_reordered_headers(tmp_path):
    source = tmp_path / "export.csv"
    lines = ["", "Location,NET_SALES_CAD,MoNtH", "", "Main,0,2025-02",
             'Main,"$1,200.50",2025-01']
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


@pytest.mark.parametrize(("source_text", "details"), [
    ("month,sales\n2025-01,100\n", ("line 1", "column", "net_sales_cad")),
    ("\nmonth,Net_sales_cad,NET_SALES_CAD\n", ("line 2", "column 3", "duplicate header")),
    ("month,net_sales_cad\n\n2025-01\n", ("line 3", "column 2", "net_sales_cad")),
    ("month,net_sales_cad\n2025-01,1,200.50\n", ("line 2", "column 3", "thousands separators")),
    ('month,net_sales_cad\n2025-01,"2,50.00"\n', ("line 2", "column 2", "net_sales_cad")),
    ("month,net_sales_cad\n2025-01,100\n2025-01,110\n", ("line 3", "column 1", "month")),
    ("month,net_sales_cad\n2025-01,100\n2024-02,110\n", ("line 3", "column 1", "month")),
    ("month,net_sales_cad\n2025-01,100\n", ("line", "column", "month", "2025-02")),
    (
        "month,net_sales_cad\n" + "".join(f"2025-{month:02d},0\n" for month in range(1, 13)),
        ("line", "column", "net_sales_cad"),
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


def test_pos_budget_breaks_whole_dollar_ties_by_month(tmp_path):
    source = tmp_path / "flat.csv"
    source.write_text("month,net_sales_cad\n" + "".join(
        f"2025-{month:02d},100\n" for month in range(1, 13)
    ), encoding="utf-8")

    result = _run_budget(tmp_path, source, annual_budget=13)
    assert result.returncode == 0, result.stderr
    rows = list(csv.DictReader(result.stdout.splitlines()))
    assert [int(row["store_budget_cad"]) for row in rows] == [2] + [1] * 11
