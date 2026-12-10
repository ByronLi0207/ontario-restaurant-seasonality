import json
import re
from codecs import BOM_UTF8
from io import BytesIO
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile

import pytest
from pypdf import PdfReader

from scripts import package_report
from scripts.check_public_text import findings, public_text
from scripts.check_release import release_differences
from scripts.package_report import (
    generation_from_latest, main, publish_examples, render_report_markdown, stage_examples,
)


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
REPORT = "ontario-restaurant-seasonality.pdf"
COPY_FILES = {
    REPORT, "summary.pdf", "chart-data.html", "chart-data.md", "seasonal-profile.png",
    "monthly-sales.csv", "seasonal-profile.csv", "seasonal-ranks.csv",
    "annual-budget.csv", "provenance.json", "report.md",
}
ARCHIVE = "report-bundle.zip"


@pytest.fixture
def generation(tmp_path):
    target = tmp_path / "runs" / "chosen"
    pdf_dir = target / "pdf"
    pdf_dir.mkdir(parents=True)
    for name in (REPORT, "summary.pdf", "chart-data.html"):
        copyfile(EXAMPLES / name, pdf_dir / name)
    for name in ("seasonal-profile.png", "monthly-sales.csv", "seasonal-profile.csv",
                 "seasonal-ranks.csv", "annual-budget.csv", "provenance.json"):
        copyfile(EXAMPLES / name, target / name)
    copyfile(ROOT / "data/ontario_restaurant_sales_2022_2025.csv", target / "normalized-sales.csv")
    (tmp_path / "latest.json").write_text(json.dumps({"generation": "runs/chosen"}), encoding="utf-8")
    return target


def _relative_pdf_links(pdf_bytes):
    reader = PdfReader(BytesIO(pdf_bytes))
    return {
        str(uri)
        for page in reader.pages
        for reference in page.get("/Annots", [])
        for uri in [reference.get_object().get("/A", {}).get("/URI")]
        if uri and "://" not in uri
    }


def test_package_keeps_pdf_links_resolvable_and_is_deterministic(generation, tmp_path):
    assert generation_from_latest(tmp_path) == generation
    first, second = tmp_path / "first", tmp_path / "second"
    publish_examples(generation, first)
    publish_examples(generation, second)
    assert set(path.name for path in first.iterdir()) == COPY_FILES | {ARCHIVE}
    assert (first / ARCHIVE).read_bytes() == (second / ARCHIVE).read_bytes()
    assert not any(findings(public_text(ARCHIVE, (first / ARCHIVE).read_bytes())).values())

    with ZipFile(first / ARCHIVE) as archive:
        assert set(archive.namelist()) == COPY_FILES | {"normalized-sales.csv"}
        assert archive.read("normalized-sales.csv") == (generation / "normalized-sales.csv").read_bytes()
        assert archive.read(REPORT) == (generation / "pdf" / REPORT).read_bytes()
        links = _relative_pdf_links(archive.read(REPORT)) | _relative_pdf_links(archive.read("summary.pdf"))
        assert links == {f"chart-data.html#figure-{n}" for n in (1, 2, 3)}
        for uri in links:
            name, _, anchor = uri.partition("#")
            member = archive.read(name)
            if anchor:
                assert f'id="{anchor}"'.encode("ascii") in member


def test_package_rejects_an_outside_generation(generation, tmp_path):
    pointer = tmp_path / "latest.json"
    pointer.write_text(json.dumps({"generation": "../other"}), encoding="utf-8")
    with pytest.raises(ValueError, match="direct directory within runs"):
        generation_from_latest(tmp_path)


def test_a_failed_stage_keeps_the_last_complete_report(generation, tmp_path, monkeypatch):
    release_root = tmp_path / "release"
    first = stage_examples(generation, release_root)
    second = stage_examples(generation, release_root)
    assert second != first
    assert generation_from_latest(release_root) == second
    assert not list(release_differences(release_root, first))

    def fail_during_write(_generation, output):
        output.mkdir()
        (output / "report.md").write_text("Partial report\n", encoding="utf-8")
        raise OSError("Interrupted staging")

    monkeypatch.setattr(package_report, "publish_examples", fail_during_write)
    with pytest.raises(OSError, match="Interrupted staging"):
        stage_examples(generation, release_root)
    assert generation_from_latest(release_root) == second
    assert set((release_root / "runs").iterdir()) == {first, second}
    assert (second / "report.md").read_bytes() == (first / "report.md").read_bytes()


def test_package_requires_an_explicit_staging_directory(tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        main([str(tmp_path)])
    assert error.value.code == 2
    assert "--examples-dir" in capsys.readouterr().err


def test_staged_bundle_matches_the_published_examples(generation, tmp_path):
    report = render_report_markdown(EXAMPLES)
    assert report == (EXAMPLES / "report.md").read_text(encoding="utf-8")
    provenance = json.loads((EXAMPLES / "provenance.json").read_text(encoding="utf-8"))
    assert f'Data retrieved {provenance["retrieved_on"]} (UTC).' in report
    assert "Median case (CAD)" in report

    assert not (EXAMPLES / ARCHIVE).exists()
    release = stage_examples(generation, tmp_path / "release")
    with ZipFile(release / ARCHIVE) as archive:
        assert set(archive.namelist()) == COPY_FILES | {"normalized-sales.csv"}
        assert {
            link.partition("#")[0]
            for link in re.findall(r"\]\(([^)]+)\)", report)
            if "://" not in link
        } <= set(archive.namelist())
        for name in COPY_FILES:
            if Path(name).suffix in {".html", ".md"}:
                bundled = archive.read(name).decode("utf-8").replace("\r\n", "\n")
                assert bundled == (EXAMPLES / name).read_text(encoding="utf-8")
            else:
                assert archive.read(name) == (EXAMPLES / name).read_bytes()
        assert archive.read("normalized-sales.csv") == (
            ROOT / "data/ontario_restaurant_sales_2022_2025.csv"
        ).read_bytes()


def test_report_markdown_accepts_utf8_bom_in_csv(tmp_path):
    name = "monthly-sales.csv"
    (tmp_path / name).write_bytes(BOM_UTF8 + (EXAMPLES / name).read_bytes())
    copyfile(EXAMPLES / "provenance.json", tmp_path / "provenance.json")

    assert render_report_markdown(tmp_path) == render_report_markdown(EXAMPLES)
