import subprocess
import sys
from pathlib import Path

from PIL import Image, PngImagePlugin
from pypdf import PdfReader, PdfWriter
import pytest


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
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    )


def commit(repo, message, email=APPROVED_EMAIL):
    git(repo, "-c", "user.name={{AUTHOR}}", "-c", f"user.email={email}",
        "commit", "-qm", message)


def scan(repo, *args):
    return subprocess.run(
        [sys.executable, str(SCANNER), *args], cwd=repo, capture_output=True, text=True
    )


def test_public_placeholders_and_approved_identity_pass(repository):
    (repository / "README.md").write_text("By {{AUTHOR}}", encoding="utf-8")
    git(repository, "add", "README.md")
    commit(repository, "Add public note")

    result = scan(repository)
    assert result.returncode == 0, result.stderr
    assert "0 credential matches" in result.stdout
    assert "0 unexpected email matches" in result.stdout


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
