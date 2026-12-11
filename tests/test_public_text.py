import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
from pypdf import PdfReader, PdfWriter
import pytest
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from scripts import check_public_text


ROOT = Path(__file__).resolve().parents[1]
SCANNER = ROOT / "scripts/check_public_text.py"
APPROVED_EMAIL = "noreply@example.com"
OTHER_EMAIL = "operator" + chr(64) + "example.invalid"
FAKE_TOKEN = "gh" + "p_" + "A" * 36


@pytest.fixture
def repository(tmp_path):
    git(tmp_path, "init", "-q")
    return tmp_path


def git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True,
    )


def commit(repo, message, email=APPROVED_EMAIL):
    git(repo, "-c", "user.name={{AUTHOR}}", "-c", f"user.email={email}",
        "commit", "--no-gpg-sign", "-qm", message)


def scan(repo, *args):
    return subprocess.run(
        [sys.executable, str(SCANNER), *args], cwd=repo, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        capture_output=True, encoding="utf-8",
    )


def test_public_placeholders_and_approved_identity_pass(repository):
    (repository / "README.md").write_text("By {{AUTHOR}}", encoding="utf-8")
    git(repository, "add", "README.md")
    commit(repository, "Add public note")

    result = scan(repository)
    assert result.returncode == 0, result.stderr
    assert "0 credential matches" in result.stdout
    assert "0 unexpected email matches" in result.stdout


def test_fixture_commit_works_when_process_config_enables_signing(repository, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "commit.gpgsign")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "true")
    monkeypatch.setenv("GIT_CONFIG_KEY_1", "gpg.program")
    monkeypatch.setenv("GIT_CONFIG_VALUE_1", str(repository / "missing-signer"))
    (repository / "README.md").write_text("Public text.\n", encoding="utf-8")
    git(repository, "add", "README.md")

    commit(repository, "Add fixture note")

    assert git(repository, "log", "-1", "--format=%G?").stdout.strip() == b"N"


def test_working_filename_and_credential_are_flagged_without_echoing_them(repository):
    (repository / f"{OTHER_EMAIL}.txt").write_text(FAKE_TOKEN, encoding="utf-8")

    result = scan(repository)
    assert result.returncode == 1
    assert "1 credential matches" in result.stdout
    assert "1 unexpected email matches" in result.stdout
    assert OTHER_EMAIL not in result.stdout + result.stderr
    assert FAKE_TOKEN not in result.stdout + result.stderr


@pytest.mark.parametrize("directory", [
    "~" + "/",
    "~" + "\\",
    "$" + "HOME/",
    "${" + "HOME}/",
    "%" + "USERPROFILE%\\",
])
def test_home_relative_path_is_flagged_without_echoing_it(repository, directory):
    private_path = directory + ".config/example/settings.ini"
    target = repository / "notes.txt"
    target.write_text(f"Local settings were read from `{private_path}`.\n", encoding="utf-8")

    result = scan(repository)
    assert result.returncode == 1
    assert "1 private path matches" in result.stdout
    assert private_path not in result.stdout + result.stderr


def test_index_is_scanned_even_after_working_file_is_cleaned(repository):
    target = repository / "example.txt"
    target.write_text(FAKE_TOKEN, encoding="utf-8")
    git(repository, "add", target.name)
    target.write_text("A clean working file.", encoding="utf-8")

    result = scan(repository)
    assert result.returncode == 1
    assert "index" in result.stdout
    assert "1 credential matches" in result.stdout


def test_history_scans_deleted_files_and_commit_metadata(repository):
    previous = repository / "old.txt"
    previous.write_text(FAKE_TOKEN, encoding="utf-8")
    git(repository, "add", previous.name)
    commit(repository, "Add temporary note", email=OTHER_EMAIL)
    git(repository, "rm", previous.name)
    commit(repository, "Remove temporary note")

    result = scan(repository)
    assert result.returncode == 1
    assert "history" in result.stdout
    assert "commit metadata" in result.stdout
    assert "1 credential matches" in result.stdout
    assert OTHER_EMAIL not in result.stdout + result.stderr


def test_pdf_and_png_metadata_are_scanned(repository):
    outputs = repository / "output"
    outputs.mkdir()
    (repository / ".gitignore").write_text("output/\n", encoding="utf-8")
    writer = PdfWriter(clone_from=PdfReader(ROOT / "examples/summary.pdf"))
    writer.add_metadata({"/Author": OTHER_EMAIL})
    writer.write(outputs / "brief.pdf")
    image_metadata = PngImagePlugin.PngInfo()
    image_metadata.add_text("Comment", FAKE_TOKEN)
    Image.new("RGB", (8, 8), "white").save(outputs / "preview.png", pnginfo=image_metadata)

    result = scan(repository, str(outputs))
    assert result.returncode == 1
    assert "1 credential matches" in result.stdout
    assert "1 unexpected email matches" in result.stdout
    assert str(outputs) not in result.stdout + result.stderr


def test_raster_ocr_filters_low_confidence_tokens(monkeypatch):
    cjk = chr(0x4E2D)
    result = f"conf\ttext\n-1\t\n91.2\tSales\n14.1\t{cjk}\n".encode("utf-8")

    def recognize(*_args, **_kwargs):
        return subprocess.CompletedProcess([], 0, stdout=result)

    monkeypatch.setattr(check_public_text.subprocess, "run", recognize)
    assert check_public_text.tesseract_words(b"png") == ["Sales"]


@pytest.fixture
def cjk_raster(ink):
    try:
        available = check_public_text.ocr_available()
    except (OSError, subprocess.SubprocessError):
        available = False
    if not available:
        pytest.skip("Tesseract and its CJK language models are required")
    font_path = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if not font_path.is_file():
        pytest.skip("The Noto Sans CJK fonts are required")

    # Form the non-English glyphs at runtime so the checkout stays English.
    pairs = ((0x4E2D, 0x6587), (0x6D4B, 0x8BD5), (0x56FE, 0x8868))
    words = ["".join(chr(point) for point in pair) for pair in pairs]
    phrase = ("" if ink == "black" else " ").join(words)
    image = Image.new("RGB", (1100, 270), "white")
    font = ImageFont.truetype(str(font_path), 78, index=2)
    draw = ImageDraw.Draw(image)
    draw.text((40, 22), phrase, font=font, fill=ink)
    draw.text((40, 140), phrase, font=font, fill=ink)
    return image, phrase


@pytest.mark.parametrize(("filename", "ink"), [
    ("preview.png", "black"),
    ("report.pdf", "black"),
    ("colored.png", "#9c2632"),
])
def test_ocr_detects_cjk_in_pixels_without_echoing_text(repository, cjk_raster, filename):
    image, phrase = cjk_raster
    destination = repository / filename
    if destination.suffix == ".png":
        image.save(destination)
    else:
        document = Canvas(str(destination))
        document.drawString(72, 680, "A public chart with vector body text.")
        document.drawImage(ImageReader(image), 72, 492, width=440, height=108)
        document.save()

    ordinary = scan(repository)
    assert ordinary.returncode == 0, ordinary.stdout + ordinary.stderr
    result = scan(repository, "--ocr")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Raster OCR: 1 unique current images" in result.stdout
    assert "0 unreadable files" in result.stdout
    assert f"raster OCR '{filename}" in result.stdout
    assert phrase not in result.stdout + result.stderr


def test_clean_zip_is_scanned_as_text(repository):
    with ZipFile(repository / "public.zip", "w", ZIP_DEFLATED) as archive:
        archive.writestr("table.csv", "month,sales\nJanuary,123\n")

    result = scan(repository)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "0 unreadable files" in result.stdout


def test_report_bundle_scans_pdf_metadata_and_image_metadata(repository):
    pdf_contents = BytesIO()
    writer = PdfWriter(clone_from=PdfReader(ROOT / "examples/summary.pdf"))
    writer.add_metadata({"/Author": OTHER_EMAIL})
    writer.write(pdf_contents)
    image_contents = BytesIO()
    image_metadata = PngImagePlugin.PngInfo()
    image_metadata.add_text("Comment", FAKE_TOKEN)
    Image.new("RGB", (8, 8), "white").save(image_contents, format="PNG", pnginfo=image_metadata)
    with ZipFile(repository / "report.zip", "w", ZIP_DEFLATED) as archive:
        archive.writestr("brief.pdf", pdf_contents.getvalue())
        archive.writestr("preview.png", image_contents.getvalue())

    result = scan(repository)
    assert result.returncode == 1
    assert "1 credential matches" in result.stdout
    assert "1 unexpected email matches" in result.stdout
    assert "0 unreadable files" in result.stdout
    assert OTHER_EMAIL not in result.stdout + result.stderr


def test_workbook_xml_is_scanned_without_extracting_members(repository):
    with ZipFile(repository / "budget.xlsx", "w", ZIP_DEFLATED) as archive:
        archive.writestr("xl/sharedStrings.xml", f"<sst><si><t>{OTHER_EMAIL}</t></si></sst>")

    result = scan(repository)
    assert result.returncode == 1
    assert "1 unexpected email matches" in result.stdout
    assert "0 unreadable files" in result.stdout


def test_historical_zip_members_and_comments_are_checked_without_echo(repository):
    archive_path = repository / "table.zip"
    member = ZipInfo(f"{OTHER_EMAIL}.csv")
    member.comment = chr(0x4E2D).encode("utf-8")
    with ZipFile(archive_path, "w") as archive:
        archive.writestr(member, FAKE_TOKEN)
        archive.comment = OTHER_EMAIL.encode("utf-8")
    git(repository, "add", archive_path.name)
    commit(repository, "Add old table")
    git(repository, "rm", archive_path.name)
    commit(repository, "Remove old table")

    result = scan(repository)
    assert result.returncode == 1
    assert "history" in result.stdout
    assert "1 CJK characters" in result.stdout
    assert "1 credential matches" in result.stdout
    assert "2 unexpected email matches" in result.stdout
    assert "0 unreadable files" in result.stdout
    assert OTHER_EMAIL not in result.stdout + result.stderr
    assert FAKE_TOKEN not in result.stdout + result.stderr


def test_invalid_zip_fails_closed(repository):
    (repository / "table.zip").write_bytes(b"Invalid archive.")

    result = scan(repository)
    assert result.returncode == 1
    assert "1 unreadable files" in result.stdout


def test_zip_member_count_is_bounded(repository):
    with ZipFile(repository / "table.zip", "w", ZIP_DEFLATED) as archive:
        for number in range(65):
            archive.writestr(f"table-{number}.csv", "month,sales\nJanuary,123\n")

    result = scan(repository)
    assert result.returncode == 1
    assert "1 unreadable files" in result.stdout


def test_zip_expanded_size_is_bounded(monkeypatch):
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("table.txt", "s" * 2048)
    payload = buffer.getvalue()
    assert len(payload) < 512
    monkeypatch.setattr(check_public_text, "MAX_ZIP_BYTES", 512)

    with pytest.raises(ValueError, match="ZIP members exceed"):
        check_public_text.zip_text(payload)
