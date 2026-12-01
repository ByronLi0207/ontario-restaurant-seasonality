import csv
import json
import subprocess
import sys
from pathlib import Path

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

    for name, page_count in ((REPORT, 7), (SUMMARY, 1)):
        text, links = _pdf_content(generation / "pdf" / name)
        assert len(text) == page_count
        assert "Ontario" in " ".join(text)
        assert "Statistics Canada" in " ".join(text)
        assert "https://doi.org/10.25318/2110001901-eng" in links
        assert (text, links) == _pdf_content(EXAMPLES / name)

    preview = _preview_thumbnail(generation / "seasonal-profile.png")
    release_preview = _preview_thumbnail(EXAMPLES / "seasonal-profile.png")
    # Tolerate platform-dependent rendering and encoding while checking the plot's appearance.
    error = ImageStat.Stat(ImageChops.difference(preview, release_preview)).mean
    assert max(error) < 4

    provenance = json.loads((generation / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["source"] == "release snapshot"
    assert provenance["observations"] == 96
    assert provenance["quality_counts"] == {"A": 96}
    assert provenance == json.loads((EXAMPLES / "provenance.json").read_text(encoding="utf-8"))

    monthly = _read_csv(generation / "monthly-sales.csv")
    profile = _read_csv(generation / "seasonal-profile.csv")
    assert len(monthly) == 96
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
