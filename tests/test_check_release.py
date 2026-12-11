import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from shutil import copytree
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pypdf import PdfWriter
from pypdf.generic import NameObject, TextStringObject

from data_report.data import SNAPSHOT_NAME
from scripts.package_report import EXAMPLE_FILE_NAMES


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
SUMMARY = "summary.pdf"
REPORT = "ontario-restaurant-seasonality.pdf"
CHART = "seasonal-profile.png"
BUNDLE = "report-bundle.zip"


@pytest.fixture
def staged(tmp_path):
    return copy_release(tmp_path / "staged")


def copy_release(target):
    copytree(EXAMPLES, target)
    with ZipFile(target / BUNDLE, "w", compression=ZIP_DEFLATED) as archive:
        for name in EXAMPLE_FILE_NAMES:
            archive.write(target / name, name)
        archive.write(ROOT / "data" / SNAPSHOT_NAME, "normalized-sales.csv")
    return target


def check(staged, examples=None):
    command = [sys.executable, "scripts/check_release.py", str(staged)]
    if examples is not None:
        command.extend(["--examples-dir", str(examples)])
    return subprocess.run(
        command, cwd=ROOT, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        capture_output=True, encoding="utf-8",
    )


def rewrite_bundle(path, replacements):
    with ZipFile(path) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        for name, contents in reversed(list(members.items())):
            archive.writestr(name, replacements.get(name, contents))


def test_accepts_platform_newlines_and_rendering_metadata(staged):
    changed = {}
    for name in ("report.md", "chart-data.html", "seasonal-ranks.csv"):
        content = (staged / name).read_text(encoding="utf-8").replace("\n", "\r\n")
        changed[name] = content.encode("utf-8-sig")
    provenance = json.loads((staged / "provenance.json").read_text(encoding="utf-8"))
    changed["provenance.json"] = json.dumps(provenance, indent=4, sort_keys=True).encode("utf-8")
    png_metadata = PngInfo()
    png_metadata.add_text("Description", "Chart from a different build")
    png = BytesIO()
    with Image.open(staged / CHART) as chart:
        chart.save(png, format="PNG", pnginfo=png_metadata)
    changed[CHART] = png.getvalue()
    for name, content in changed.items():
        (staged / name).write_bytes(content)
    writer = PdfWriter(clone_from=staged / SUMMARY)
    writer.add_metadata({"/CreationDate": "D:20000101000000Z"})
    writer.write(staged / SUMMARY)
    changed[SUMMARY] = (staged / SUMMARY).read_bytes()
    rewrite_bundle(staged / BUNDLE, changed)

    result = check(staged)

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name,updated", [
    ("report.md", b"\nSeasonal summary changed.\n"),
    ("seasonal-ranks.csv", b"full_service,1,1,1,1\n"),
])
def test_detects_report_and_rank_drift(staged, name, updated):
    with (staged / name).open("ab") as stream:
        stream.write(updated)

    result = check(staged)

    assert result.returncode == 1
    assert name in result.stderr


def test_detects_pdf_link_drift(staged):
    writer = PdfWriter(clone_from=staged / SUMMARY)
    annotation = writer.pages[0]["/Annots"][0].get_object()
    annotation["/A"][NameObject("/URI")] = TextStringObject("https://example.com/updated-source")
    writer.write(staged / SUMMARY)
    rewrite_bundle(staged / BUNDLE, {SUMMARY: (staged / SUMMARY).read_bytes()})

    result = check(staged)

    assert result.returncode == 1
    assert f"{SUMMARY} differs from the committed example" in result.stderr.splitlines()


@pytest.mark.parametrize("change", ["text", "page count"])
def test_detects_pdf_page_drift(staged, change):
    writer = PdfWriter(clone_from=staged / SUMMARY)
    if change == "text":
        contents = writer.pages[0].get_contents()
        original = contents.get_data()
        updated = original.replace(b"Plan for the sales calendar", b"Plan for last year's sales")
        assert updated != original
        contents.set_data(updated)
        writer.pages[0].replace_contents(contents)
    else:
        writer.add_blank_page()
    writer.write(staged / SUMMARY)
    rewrite_bundle(staged / BUNDLE, {SUMMARY: (staged / SUMMARY).read_bytes()})

    result = check(staged)

    assert result.returncode == 1
    assert f"{SUMMARY} differs from the committed example" in result.stderr.splitlines()


def test_detects_bundle_member_drift(staged):
    rewrite_bundle(staged / BUNDLE, {"normalized-sales.csv": b"changed\n"})

    result = check(staged)

    assert result.returncode == 1
    assert f"{BUNDLE}/normalized-sales.csv" in result.stderr


def test_detects_bundle_table_drift(staged):
    rewrite_bundle(staged / BUNDLE, {"annual-budget.csv": b"changed\n"})

    result = check(staged)

    assert result.returncode == 1
    assert f"{BUNDLE}/annual-budget.csv differs from its standalone file" in result.stderr


def test_requires_the_staged_bundle(staged):
    (staged / BUNDLE).unlink()

    result = check(staged)

    assert result.returncode == 1
    assert f"{BUNDLE} could not be read" in result.stderr


@pytest.mark.parametrize("name", [CHART, REPORT, SUMMARY])
@pytest.mark.parametrize("side", ["staged release", "committed examples"])
def test_detects_bundle_asset_drift(staged, tmp_path, name, side):
    examples = copy_release(tmp_path / "examples")
    altered = staged if side == "staged release" else examples
    loose_asset = altered / name
    replacement = BytesIO()
    if name == CHART:
        with Image.open(loose_asset) as chart:
            chart.transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(replacement, format="PNG")
    else:
        writer = PdfWriter(clone_from=loose_asset)
        writer.add_metadata({"/CreationDate": "D:20000101000000Z"})
        writer.write(replacement)
    assert replacement.getvalue() != loose_asset.read_bytes()
    rewrite_bundle(altered / BUNDLE, {name: replacement.getvalue()})

    result = check(staged, examples)

    assert result.returncode == 1
    assert f"{BUNDLE}/{name} differs from its standalone file in the {side}" in result.stderr


def test_reports_missing_artifact(staged):
    (staged / SUMMARY).unlink()

    result = check(staged)

    assert result.returncode == 1
    assert f"{SUMMARY} could not be read" in result.stderr
