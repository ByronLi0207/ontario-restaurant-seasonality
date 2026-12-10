import csv
import json
from fractions import Fraction

import pytest

from data_report import __main__ as cli
from data_report.analysis import MonthSummary


def _csv_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def test_annual_budget_shares_use_exact_monthly_medians():
    from data_report.budget import annual_budget_shares

    profile = {
        1: MonthSummary(Fraction(7, 2), Fraction(1), Fraction(20)),
        2: MonthSummary(Fraction(5, 2), Fraction(1), Fraction(40)),
    }

    shares = annual_budget_shares(profile)

    assert shares == {1: Fraction(7, 12), 2: Fraction(5, 12)}
    assert sum(shares.values()) == 1


def test_allocation_reconciles_and_breaks_remainder_ties_by_month():
    from data_report.budget import allocate_annual_budget

    shares = {3: Fraction(1, 5), 1: Fraction(2, 5), 2: Fraction(2, 5)}

    assert allocate_annual_budget(shares, 7) == {1: 3, 2: 3, 3: 1}
    assert allocate_annual_budget(shares, 4) == {1: 2, 2: 1, 3: 1}
    assert allocate_annual_budget(shares, 0) == {1: 0, 2: 0, 3: 0}


def test_allocation_requires_normalized_nonnegative_exact_shares():
    from data_report.budget import allocate_annual_budget

    with pytest.raises(ValueError, match="sum to 1"):
        allocate_annual_budget({1: Fraction(1, 2)}, 12)
    with pytest.raises(ValueError, match="nonnegative"):
        allocate_annual_budget({1: Fraction(2), 2: Fraction(-1)}, 12)
    with pytest.raises(ValueError, match="whole dollars"):
        allocate_annual_budget({1: Fraction(1)}, -1)


def test_custom_budget_csv_matches_report_allocations(tmp_path, monkeypatch, capsys):
    target = "1001"
    for series in ("full_service", "limited_service"):
        budget_output = tmp_path / series
        assert cli.main(["--series", series, "--output-dir", str(budget_output),
                         "--annual-budget-cad", target]) == 0
        assert {path.name for path in budget_output.iterdir()} == {"annual-budget.csv"}
        assert str(budget_output / "annual-budget.csv") in capsys.readouterr().out

    def mock_render(bundle, cache, results, provenance):
        (bundle / "pdf").mkdir(parents=True)
        for name in ("pdf/ontario-restaurant-seasonality.pdf", "pdf/summary.pdf",
                     "seasonal-profile.png"):
            (bundle / name).write_bytes(b"fixture")

    monkeypatch.setattr(cli, "_render", mock_render)
    assert cli.main(["--report", "--snapshot", "--output-dir", str(tmp_path),
                     "--annual-budget-cad", target]) == 0

    pointer = json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))
    generation = tmp_path / pointer["generation"]
    rows = _csv_rows(generation / "annual-budget.csv")
    profile_rows = _csv_rows(generation / "seasonal-profile.csv")
    shares = {(row["month"], row["series"]): row["annual_budget_share"]
              for row in profile_rows}

    assert len(rows) == 24
    for series in ("full_service", "limited_service"):
        series_rows = [row for row in rows if row["series"] == series]
        assert series_rows == _csv_rows(tmp_path / series / "annual-budget.csv")
        assert [row["month"] for row in series_rows] == [f"{month:02d}" for month in range(1, 13)]
        assert all(row["annual_budget_cad"] == target for row in series_rows)
        assert sum(int(row["allocated_cad"]) for row in series_rows) == int(target)
        assert all(row["annual_budget_share"] == shares[row["month"], series]
                   for row in series_rows)
