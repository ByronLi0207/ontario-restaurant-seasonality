"""Check public files, the Git index, and reachable commits for disclosure patterns."""

import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import logging
from pathlib import Path
import re
import subprocess
import sys
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
import zlib

from PIL import Image
from pypdf import PdfReader
from pypdf.errors import PyPdfError


CJK = re.compile(
    r"[\u1100-\u11ff\u2e80-\u33ff\u3400-\u4dbf\u4e00-\u9fff"
    r"\ua960-\ua97f\uac00-\ud7ff\uf900-\ufaff\ufe30-\ufe4f\uff65-\uffdc"
    r"\U0001b000-\U0001b2ff\U0001f200-\U0001f2ff"
    r"\U00020000-\U0002fa1f\U00030000-\U0003347f]"
)
PRIVATE_PATH = re.compile(
    r"/(?:Users|home|Volumes|private/var/folders)/[^\s/]+"
    r"|[a-z]:[\\/](?:Users|Documents and Settings)[\\/]"
    r"|(?<![\w/\\])(?:~|\$(?:HOME|\{HOME\})|%USERPROFILE%)[\\/][^\s/\\]",
    re.IGNORECASE,
)
EMAIL = re.compile(r"[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9-]+(?:\.[A-Z0-9-]+)+", re.IGNORECASE)
APPROVED_EMAILS = {"noreply@example.com"}
CONTACT_PHONE = re.compile(
    r"(?:\b(?:phone|tel(?:ephone)?|mobile)\s*[:=]\s*(?:\+?1[ .-]?)?|\+1[ .-])"
    r"(?:\([2-9]\d{2}\)|[2-9]\d{2})[ .-]?[2-9]\d{2}[ .-]?\d{4}\b",
    re.IGNORECASE,
)
CREDENTIAL = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{50,255}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}|glpat-[A-Za-z0-9_-]{20,255}"
    r"|xox[baprs]-(?:[A-Za-z0-9]+-){1,3}[A-Za-z0-9]{8,}"
    r"|(?:sk|rk)_live_[A-Za-z0-9]{16,}|sk-[A-Za-z0-9_-]{20,255}"
    r"|AIza[A-Za-z0-9_-]{35})(?![A-Za-z0-9_])"
    r"|-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"
    r"|(?i:\b(?:api[_-]?key|client[_-]?secret|aws[_-]?secret[_-]?access[_-]?key"
    r"|access[_-]?token|auth[_-]?token|password)\s*[:=]\s*)"
    r"[\"']?[A-Za-z0-9_~+/=-]{16,255}"
    r"|https?://[^\s:/@]+:[^\s/@]+@",
)
COUNT_LABELS = (
    "CJK characters", "private path matches", "credential matches",
    "unexpected email matches", "contact phone matches",
)
MAX_ZIP_BYTES = 32_000_000
MAX_ZIP_MEMBERS = 64


def findings(text):
    return Counter(dict(zip(COUNT_LABELS, (
        len(CJK.findall(text)),
        len(PRIVATE_PATH.findall(text)),
        len(CREDENTIAL.findall(text)),
        sum(email.lower() not in APPROVED_EMAILS for email in EMAIL.findall(text)),
        len(CONTACT_PHONE.findall(text)),
    ))))


def describe(counts):
    return ", ".join(f"{counts[label]} {label}" for label in COUNT_LABELS)


def git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args], stderr=subprocess.DEVNULL
    )


def git_records(*args):
    return (entry for entry in git(*args).split(b"\0") if entry)


def pdf_text(data):
    reader = PdfReader(BytesIO(data))
    pages = [page.extract_text() or "" for page in reader.pages]
    if not any(page.strip() for page in pages):
        raise ValueError("PDF has no extractable text")
    metadata = [str(value) for value in (reader.metadata or {}).values()]
    annotations = []
    for page in reader.pages:
        for entry in page.get("/Annots", []):
            annotation = entry.get_object()
            annotations.extend(str(annotation.get(key, "")) for key in ("/Contents", "/T"))
            if "/A" in annotation:
                annotations.append(str(annotation["/A"].get("/URI", "")))
    return "\n".join(pages + metadata + annotations)


def zip_text(data):
    """Scan bounded member content, names, and comments without extraction."""
    if len(data) > MAX_ZIP_BYTES:
        raise ValueError("ZIP archive exceeds the scan limit")
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if (len(members) > MAX_ZIP_MEMBERS
                    or sum(member.file_size for member in members) > MAX_ZIP_BYTES):
                raise ValueError("ZIP members exceed the scan limit")
            chunks = [archive.comment.decode("utf-8-sig")]
            for member in members:
                if member.compress_type not in {ZIP_DEFLATED, ZIP_STORED}:
                    raise ValueError("ZIP member uses unsupported compression")
                chunks.extend((
                    member.orig_filename,
                    member.comment.decode("utf-8-sig"),
                    public_text(member.orig_filename, archive.read(member), allow_archive=False),
                ))
    except (BadZipFile, EOFError, RuntimeError, zlib.error) as error:
        raise ValueError("Could not scan ZIP contents") from error
    return "\n".join(chunks)


def public_text(filename, data, *, allow_archive=True):
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return pdf_text(data)
    if suffix == ".png":
        with Image.open(BytesIO(data)) as image:
            image.verify()
            return "\n".join(value for value in image.info.values() if isinstance(value, str))
    if suffix in {".zip", ".xlsx"}:
        if not allow_archive:
            raise ValueError("Nested archives are outside the scan format")
        return zip_text(data)
    return data.decode("utf-8-sig")


def working_files(extras):
    files = {}
    for entry in git_records("ls-files", "-z", "--cached", "--others", "--exclude-standard"):
        name = entry.decode("utf-8")
        file = Path(name)
        if file.exists() or file.is_symlink():
            files[file] = name
    for path in extras:
        if path.is_symlink() or path.is_file():
            files[path] = path.name if path.is_absolute() else path.as_posix()
        elif path.is_dir():
            for child in path.rglob("*"):
                if child.is_symlink() or child.is_file():
                    relative_name = (Path(path.name) / child.relative_to(path)).as_posix()
                    files[child] = relative_name if path.is_absolute() else child.as_posix()
        else:
            raise ValueError("An additional scan path does not exist")
    return files


def reachable_commits():
    args = ["rev-list", "--all"]
    # Include a detached HEAD. Newly initialized repositories have no HEAD commit.
    try:
        git("rev-parse", "--verify", "HEAD")
    except subprocess.CalledProcessError:
        pass
    else:
        args.append("HEAD")
    return git(*args).decode("ascii").splitlines()


class PublicScan:
    def __init__(self):
        self.counts = Counter()
        self.files = set()
        self.git_blobs = set()
        self.errors = 0

    def report(self, origin, name, counts):
        self.counts.update(counts)
        if any(counts.values()):
            safe_name = "[redacted filename]" if name and any(findings(name).values()) else repr(name)
            print(f"{origin} {safe_name if name else ''}: {describe(counts)}")

    def report_error(self, origin, name):
        self.errors += 1
        safe_name = "[redacted filename]" if any(findings(name).values()) else repr(name)
        print(f"{origin} {safe_name}: could not scan this file safely")

    def visit(self, origin, name, data):
        key = (name, sha256(data).digest())
        if key in self.files:
            return
        self.files.add(key)
        try:
            contents = public_text(name, data)
        except (OSError, ValueError, PyPdfError, TypeError, KeyError, AttributeError):
            self.report_error(origin, name)
            return
        self.report(origin, name, findings(f"{name}\n{contents}"))

    def visit_blob(self, origin, name, mode, object_id):
        if (name, object_id) in self.git_blobs:
            return
        self.git_blobs.add((name, object_id))
        if mode not in (b"100644", b"100755"):
            self.report_error(origin, name)
            return
        self.visit(origin, name, git("cat-file", "blob", object_id.decode("ascii")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", type=Path, help="also scan these files or directories")
    args = parser.parse_args()
    logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)

    scan = PublicScan()
    try:
        for path, name in sorted(working_files(args.paths).items()):
            if path.is_symlink() or not path.is_file():
                scan.report_error("working file", name)
                continue
            scan.visit("working file", name, path.read_bytes())

        for entry in git_records("ls-files", "--stage", "-z"):
            info, filename = entry.split(b"\t", 1)
            mode, object_id, _stage = info.split()
            scan.visit_blob("index", filename.decode("utf-8"), mode, object_id)

        commits = reachable_commits()
        for commit in commits:
            metadata = git("cat-file", "commit", commit).decode("utf-8")
            scan.report(f"commit metadata {commit[:8]}", "", findings(metadata))
            for entry in git_records("ls-tree", "-r", "-z", commit):
                info, filename = entry.split(b"\t", 1)
                mode, _kind, object_id = info.split()
                scan.visit_blob(f"history {commit[:8]}", filename.decode("utf-8"), mode, object_id)
    except (OSError, ValueError, subprocess.CalledProcessError):
        print("Public text scan could not read a required Git or file record.", file=sys.stderr)
        return 1

    print(f"Public text scan: {len(scan.files)} file versions, {len(commits)} commits, "
          f"{describe(scan.counts)}, {scan.errors} unreadable files")
    return int(any(scan.counts.values()) or bool(scan.errors))


if __name__ == "__main__":
    raise SystemExit(main())
