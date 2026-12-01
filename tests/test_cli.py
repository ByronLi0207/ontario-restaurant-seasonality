import csv
import json
import subprocess
import sys
from calendar import month_name
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from statistics import median

from PIL import Image, ImageChops, ImageStat
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
REPORT = "ontario-restaurant-seasonality.pdf"
SUMMARY = "summary.pdf"


def _read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _pdf_content(path):
    reader = PdfReader(path)
    text = [" ".join(page.extract_text().split()) for page in reader.pages]
    links = set()
    for page in reader.pages:
        for reference in page.get("/Annots", []):
            action = reference.get_object().get("/A", {})
            if "/URI" in action:
                links.add(action["/URI"])
    return text, links


def _preview_thumbnail(path):
    with Image.open(path) as image:
        assert image.format == "PNG"
        assert image.width >= 1000
        return image.convert("RGB").resize((180, 94), Image.Resampling.LANCZOS)


def _extrema(rows, series, column):
    candidates = [row for row in rows if row["series"] == series]
    low = min(candidates, key=lambda row: float(row[column]))
    high = max(candidates, key=lambda row: float(row[column]))
    return ((low["month"], float(low[column])), (high["month"], float(high[column])))


def _check_release_readme(provenance, monthly, profile, rankings):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    vintage = date.fromisoformat(provenance["retrieved_on"])
    assert f"retrieved on {month_name[vintage.month]} {vintage.day}, {vintage.year}" in readme

    full_low, full_high = _extrema(profile, "full_service", "monthly_median")
    limited_low, limited_high = _extrema(profile, "limited_service", "monthly_median")
    assert f"{month_name[int(full_low[0])]} had the lowest median monthly index" in readme
    assert f"{full_low[1]:.1f} for full-service and {limited_low[1]:.1f} for limited-service" in readme
    assert f"{month_name[int(full_high[0])]} led the full-service monthly index ({full_high[1]:.1f})" in readme

    monthly_medians = sorted(
        (float(row["monthly_median"]), row["month"])
        for row in profile if row["series"] == "limited_service"
    )
    runner_up, winner = monthly_medians[-2:]
    assert (f"{month_name[int(limited_high[0])]} had the highest median monthly index "
            f"({limited_high[1]:.1f}), just {winner[0] - runner_up[0]:.2f} index points "
            f"ahead of {month_name[int(runner_up[1])]}") in readme

    nominal_medians = {
        month: median(int(row["receipts_cad_thousands"]) for row in monthly
                      if row["series"] == "limited_service" and row["reference_month"].endswith("-" + month))
        for month in (row["month"] for row in profile if row["series"] == "limited_service")
    }
    nominal_leader = max(nominal_medians, key=nominal_medians.get)
    assert f"{month_name[int(nominal_leader)]} had the highest median nominal monthly sales" in readme
    full_daily, _ = _extrema(profile, "full_service", "daily_median")
    limited_daily, daily_high = _extrema(profile, "limited_service", "daily_median")
    assert f"{full_daily[1]:.1f} for full-service and {limited_daily[1]:.1f} for limited-service" in readme
    assert (f"{month_name[int(daily_high[0])]} had the highest median per-calendar-day "
            f"index for limited service ({daily_high[1]:.1f})") in readme

    for year in ("2022", "2023", "2024", "2025"):
        annual = rankings["limited_service", "monthly", "single_year", year]["highest_months"]
        omitted = rankings["limited_service", "monthly", "omit_year", year]["highest_months"]
        leaders = [" / ".join(month_name[int(month)] for month in entry.split("|"))
                   for entry in (annual, omitted)]
        assert f"| {year} | {leaders[0]} | {leaders[1]} |" in readme


def test_snapshot_command_builds_reader_deliverables(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "data_report", "--snapshot", "--output-dir", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert result.returncode == 0, result.stderr
    assert "Processed 96 observations (release snapshot)." in result.stdout
    pointer = json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))
    relative_path = Path(pointer["generation"])
    assert relative_path.parts[0] == "runs" and len(relative_path.parts) == 2
    generation = tmp_path / relative_path
    assert not (generation / "source-archive.zip").exists()

    for name, page_count in ((REPORT, 7), (SUMMARY, 1)):
        text, links = _pdf_content(generation / "pdf" / name)
        assert len(text) == page_count
        assert "ontario" in " ".join(text).casefold()
        assert "Statistics Canada" in " ".join(text)
        assert "https://doi.org/10.25318/2110001901-eng" in links
        assert (text, links) == _pdf_content(EXAMPLES / name)

    preview = _preview_thumbnail(generation / "seasonal-profile.png")
    release_preview = _preview_thumbnail(EXAMPLES / "seasonal-profile.png")
    # Tolerate platform-dependent rendering and encoding while checking the plot's appearance.
    error = ImageStat.Stat(ImageChops.difference(preview, release_preview)).mean
    assert max(error) < 4

    rebuilt_report = PdfReader(generation / "pdf" / REPORT)
    published_report = PdfReader(EXAMPLES / REPORT)
    _, report_links = _pdf_content(generation / "pdf" / REPORT)
    chart_html = (generation / "pdf/chart-data.html").read_text(encoding="utf-8")
    assert chart_html == (EXAMPLES / "chart-data.html").read_text(encoding="utf-8")
    for number in (1, 2, 3):
        assert f"chart-data.html#figure-{number}" in report_links
        assert f'id="figure-{number}"' in chart_html
    assert "annual-budget.csv" in report_links
    assert (generation / "pdf/annual-budget.csv").read_bytes() == (
        generation / "annual-budget.csv"
    ).read_bytes()
    for page_index in (1, 2, 3):
        rebuilt_chart = rebuilt_report.pages[page_index].images[0].image
        published_chart = published_report.pages[page_index].images[0].image
        images = [image.convert("RGB").resize((180, 94), Image.Resampling.LANCZOS)
                  for image in (rebuilt_chart, published_chart)]
        assert max(ImageStat.Stat(ImageChops.difference(*images)).mean) < 4

    provenance = json.loads((generation / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["source"] == "release snapshot"
    assert provenance["observations"] == 96
    assert provenance["quality_counts"] == {"A": 96}
    normalized = (generation / "normalized-sales.csv").read_bytes()
    assert normalized == (ROOT / "data/ontario_restaurant_sales_2022_2025.csv").read_bytes()
    assert sha256(normalized).hexdigest() == provenance["snapshot_sha256"]
    assert provenance["publication_symbol_counts"] == {}
    assert provenance == json.loads((EXAMPLES / "provenance.json").read_text(encoding="utf-8"))

    monthly = _read_csv(generation / "monthly-sales.csv")
    profile = _read_csv(generation / "seasonal-profile.csv")
    assert len(monthly) == 96
    assert monthly == _read_csv(EXAMPLES / "monthly-sales.csv")
    assert all(row["publication_symbol"] == "" for row in monthly)
    assert monthly[0]["receipts_cad_thousands"] == "468934"
    assert len(profile) == 24
    assert profile == _read_csv(EXAMPLES / "seasonal-profile.csv")
    assert _extrema(profile, "full_service", "monthly_median") == (
        ("02", 82.764751), ("12", 113.862664)
    )
    assert _extrema(profile, "limited_service", "monthly_median") == (
        ("02", 83.686629), ("08", 108.283952)
    )
    assert _extrema(profile, "full_service", "daily_median") == (
        ("01", 82.632481), ("12", 111.720087)
    )
    assert _extrema(profile, "limited_service", "daily_median") == (
        ("01", 86.261904), ("06", 107.014371)
    )
    rankings = _read_csv(generation / "seasonal-ranks.csv")
    assert len(rankings) == 32
    assert rankings == _read_csv(EXAMPLES / "seasonal-ranks.csv")
    by_group = {
        (row["series"], row["basis"], row["comparison"], row["year"]): row
        for row in rankings
    }
    annual_leaders = [
        by_group["limited_service", "monthly", "single_year", year]["highest_months"]
        for year in ("2022", "2023", "2024", "2025")
    ]
    assert annual_leaders == ["07", "07", "08", "08"]
    assert by_group["limited_service", "monthly", "omit_year", "2025"]["highest_months"] == "07"
    assert by_group["full_service", "monthly", "omit_year", "2025"]["lowest_months"] == "01"
    for year in ("2022", "2023", "2024", "2025"):
        assert by_group["limited_service", "daily", "omit_year", year]["highest_months"] == "06"
    assert all(
        row["lowest_months"] == "01"
        for row in rankings
        if row["basis"] == "daily" and row["comparison"] == "omit_year"
    )
    _check_release_readme(provenance, monthly, profile, by_group)

    budget = _read_csv(generation / "annual-budget.csv")
    assert budget == _read_csv(EXAMPLES / "annual-budget.csv")
    shares = {(row["month"], row["series"]): row["annual_budget_share"] for row in profile}
    for series in ("full_service", "limited_service"):
        rows = [row for row in budget if row["series"] == series]
        assert [row["month"] for row in rows] == [f"{month:02d}" for month in range(1, 13)]
        assert {row["annual_budget_cad"] for row in rows} == {"960000"}
        assert sum(int(row["allocated_cad"]) for row in rows) == 960_000
        for row in rows:
            assert row["annual_budget_share"] == shares[row["month"], series]
        reported_share = sum(Decimal(row["annual_budget_share"]) for row in rows)
        assert abs(reported_share - 1) < Decimal("0.000000001")

    february = next(row for row in budget if row["series"] == "full_service" and row["month"] == "02")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    nominal_stress = round(800 * Decimal(february["monthly_median_index"]))
    assert f"CAD ${nominal_stress:,}" in readme
    assert f"CAD ${int(february['allocated_cad']):,}" in readme


def test_chart_companion_matches_the_public_csvs():
    from scripts.chart_data import render_chart_data

    assert render_chart_data(EXAMPLES) == (EXAMPLES / "chart-data.md").read_text(encoding="utf-8")


def test_rank_export_preserves_ties(tmp_path):
    from data_report.__main__ import _write_ranks
    from data_report.analysis import PERIODS, SERIES, analyze

    results = analyze({series: {period: 1000 for period in PERIODS} for series in SERIES})
    target = tmp_path / "ranks.csv"
    _write_ranks(target, results)
    first = _read_csv(target)[0]
    every_month = "|".join(f"{month:02d}" for month in range(1, 13))
    assert first["lowest_months"] == first["highest_months"] == every_month


def test_index_export_rounds_exact_fraction_halfway_values():
    from fractions import Fraction

    from data_report.__main__ import _index_text

    assert _index_text(Fraction(1_000_000_005, 10_000_000)) == "100.000000"
    assert _index_text(Fraction(1_000_000_015, 10_000_000)) == "100.000002"
