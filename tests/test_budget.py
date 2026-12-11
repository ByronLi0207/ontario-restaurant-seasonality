import csv
import json
from fractions import Fraction

import pytest

from data_report import __main__ as cli, pos_budget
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


@pytest.mark.parametrize("main, inputs", [
    pytest.param(cli.main, [], id="ontario"),
    pytest.param(pos_budget.main, ["examples/pos-monthly-sales.csv"], id="pos"),
])
def test_fractional_annual_budget_explains_whole_dollars(main, inputs, capsys):
    with pytest.raises(SystemExit) as error:
        main([*inputs, "--series", "limited_service", "--annual-budget-cad", "1200000.5"])

    assert error.value.code == 2
    captured = capsys.readouterr()
    message = captured.err.splitlines()[-1]
    assert "--annual-budget-cad" in message
    assert "1200000.5" in message
    assert "whole Canadian dollars" in message
    assert "for example 1200000" in message
    assert captured.out == ""


def test_budget_files_keep_both_formats_and_warn_on_overwrite(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for series in ("full_service", "limited_service"):
        assert cli.main(["--series", series, "--annual-budget-cad", "960000"]) == 0
        assert capsys.readouterr().err == ""

    output = tmp_path / "output"
    full_service = output / "annual-budget-full_service.csv"
    limited_service = output / "annual-budget-limited_service.csv"
    assert {file.name for file in output.iterdir()} == {full_service.name, limited_service.name}
    assert {row["series"] for row in _csv_rows(full_service)} == {"full_service"}
    assert {row["series"] for row in _csv_rows(limited_service)} == {"limited_service"}
    original_limited_service = limited_service.read_bytes()

    assert cli.main(["--series", "full_service", "--annual-budget-cad", "1001"]) == 0
    warning = capsys.readouterr().err
    assert f"Overwrote {full_service.relative_to(tmp_path)}." in warning
    assert "--output-dir" in warning
    assert sum(int(row["allocated_cad"]) for row in _csv_rows(full_service)) == 1001
    assert limited_service.read_bytes() == original_limited_service


@pytest.mark.parametrize("series", ["full_service", "limited_service"])
def test_prior_year_budget_uses_latest_ontario_sales_shares(tmp_path, capsys, series):
    from data_report.budget import allocate_annual_budget

    target = 960_000
    options = ["--series", series, "--annual-budget-cad", str(target), "--output-dir", str(tmp_path)]
    assert cli.main(options) == 0
    default_path = tmp_path / f"annual-budget-{series}.csv"
    default_csv = default_path.read_bytes()
    capsys.readouterr()

    assert cli.main([*options, "--prior-year"]) == 0
    captured = capsys.readouterr()
    prior_year_path = tmp_path / f"annual-budget-{series}-prior-year.csv"
    assert "2025 Ontario sales shares" in captured.out
    assert str(prior_year_path) in captured.out
    assert captured.err == ""
    assert default_path.read_bytes() == default_csv

    sales = {}
    for row in _csv_rows(cli.SNAPSHOT_DIRECTORY / "ontario_restaurant_sales_2022_2025.csv"):
        if row["series"] == series and row["reference_month"].startswith("2025-"):
            sales[int(row["reference_month"][-2:])] = int(row["receipts_cad_thousands"])
    total_sales = sum(sales.values())
    shares = {month: Fraction(value, total_sales) for month, value in sales.items()}
    allocation = allocate_annual_budget(shares, target)

    rows = _csv_rows(prior_year_path)
    assert [row["month"] for row in rows] == [f"{month:02d}" for month in range(1, 13)]
    for month, row in enumerate(rows, start=1):
        assert row.keys() == {"month", "series", "source_year", "annual_budget_share",
                              "annual_budget_cad", "allocated_cad"}
        assert row["series"] == series
        assert row["source_year"] == "2025"
        assert float(row["annual_budget_share"]) == pytest.approx(float(shares[month]), abs=1e-10)
        assert int(row["annual_budget_cad"]) == target
        assert int(row["allocated_cad"]) == allocation[month]
    assert sum(int(row["allocated_cad"]) for row in rows) == target


def test_prior_year_budget_requires_series(capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(["--report", "--snapshot", "--prior-year"])
    assert error.value.code == 2
    assert "--prior-year requires --series" in capsys.readouterr().err


@pytest.mark.parametrize(("region", "slug", "january_budget", "years"), [
    ("Canada", "canada", 66729, "2022 to 2025"),
    ("British Columbia", "british-columbia", 68354, "2022 to 2025"),
    ("Prince Edward Island", "prince-edward-island", 52343, "2024 to 2025"),
])
def test_budget_uses_selected_region_from_bundled_archive(tmp_path, capsys, region, slug, january_budget, years):
    options = ["--series", "full_service", "--annual-budget-cad", "960000", "--output-dir", str(tmp_path)]
    assert cli.main(options) == 0
    ontario_csv = tmp_path / "annual-budget-full_service.csv"
    original = ontario_csv.read_bytes()
    capsys.readouterr()

    assert cli.main([*options, "--region", region, "--details"]) == 0
    captured = capsys.readouterr()
    assert f"Used {region} sales shares." in captured.out
    assert f"Statistics Canada data for {years}, retrieved 2026-12-01." in captured.out
    assert captured.err == ""
    assert ontario_csv.read_bytes() == original

    rows = _csv_rows(tmp_path / f"annual-budget-full_service-{slug}.csv")
    assert [row["month"] for row in rows] == [f"{month:02d}" for month in range(1, 13)]
    assert sum(int(row["allocated_cad"]) for row in rows) == 960000
    assert int(rows[0]["allocated_cad"]) == january_budget


def test_regional_prior_year_and_report_mode(tmp_path, capsys):
    assert cli.main([
        "--series", "full_service", "--region", "Canada", "--prior-year", "--output-dir", str(tmp_path),
    ]) == 0
    rows = _csv_rows(tmp_path / "annual-budget-full_service-canada-prior-year.csv")
    assert {row["source_year"] for row in rows} == {"2025"}
    assert rows[0]["allocated_cad"] == "67386"
    assert "Used 2025 Canada sales shares." in capsys.readouterr().out

    with pytest.raises(SystemExit) as error:
        cli.main(["--report", "--snapshot", "--region", "Canada"])
    assert error.value.code == 2
    assert "--region requires --series" in capsys.readouterr().err


def test_standalone_budget_rejects_conflicting_regions(tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main([
            "--series", "limited_service", "--annual-budget-cad", "120000",
            "--region", "British Columbia", "--region", "Alberta", "--output-dir", str(tmp_path),
        ])

    assert error.value.code == 2
    captured = capsys.readouterr()
    assert "Conflicting values for --region: 'British Columbia', 'Alberta'." in captured.err
    assert "Keep one value for --region." in captured.err
    assert captured.out == ""
    assert list(tmp_path.iterdir()) == []


def test_custom_budget_csv_matches_report_allocations(tmp_path, monkeypatch, capsys):
    target = "1001"
    for series in ("full_service", "limited_service"):
        budget_output = tmp_path / series
        budget_name = f"annual-budget-{series}.csv"
        assert cli.main(["--series", series, "--output-dir", str(budget_output),
                         "--annual-budget-cad", target]) == 0
        assert {path.name for path in budget_output.iterdir()} == {budget_name}
        assert str(budget_output / budget_name) in capsys.readouterr().out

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
        assert series_rows == _csv_rows(tmp_path / series / f"annual-budget-{series}.csv")
        assert [row["month"] for row in series_rows] == [f"{month:02d}" for month in range(1, 13)]
        assert all(row["annual_budget_cad"] == target for row in series_rows)
        assert sum(int(row["allocated_cad"]) for row in series_rows) == int(target)
        assert all(row["annual_budget_share"] == shares[row["month"], series]
                   for row in series_rows)
