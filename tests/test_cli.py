import csv
import json
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]


def test_snapshot_command_builds_reader_deliverables(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "data_report", "--snapshot", "--output-dir", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "96" in result.stdout

    brief = PdfReader(tmp_path / "pdf/ontario-restaurant-seasonality.pdf")
    summary = PdfReader(tmp_path / "pdf/summary.pdf")
    assert 6 <= len(brief.pages) <= 8
    assert len(summary.pages) == 1
    for reader in (brief, summary):
        text = " ".join(page.extract_text() for page in reader.pages)
        assert "Ontario" in text
        assert "Statistics Canada" in text

    assert (tmp_path / "seasonal-profile.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    provenance = json.loads((tmp_path / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["source"] == "release snapshot"
    assert provenance["observations"] == 96
    assert provenance["quality_counts"] == {"A": 96}

    with (tmp_path / "monthly-sales.csv").open(newline="", encoding="utf-8") as stream:
        monthly = list(csv.DictReader(stream))
    with (tmp_path / "seasonal-profile.csv").open(newline="", encoding="utf-8") as stream:
        profile = list(csv.DictReader(stream))
    assert len(monthly) == 96
    assert monthly[0]["receipts_cad_thousands"] == "468934"
    assert len(profile) == 24
    december = next(
        row for row in profile if row["month"] == "12" and row["series"] == "full_service"
    )
    assert float(december["monthly_median"]) == 113.862664
