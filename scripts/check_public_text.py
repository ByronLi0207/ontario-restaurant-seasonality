"""Check public filenames, text files and generated PDF text before release."""

import argparse
import re
import subprocess
from pathlib import Path

from PIL import Image
from pypdf import PdfReader


CJK = re.compile(
    r"[\u1100-\u11ff\u2e80-\u33ff\u3400-\u4dbf\u4e00-\u9fff"
    r"\ua960-\ua97f\uac00-\ud7ff\uf900-\ufaff\ufe30-\ufe4f\uff65-\uffdc"
    r"\U0001b000-\U0001b2ff\U0001f200-\U0001f2ff"
    r"\U00020000-\U0002fa1f\U00030000-\U0003347f]"
)
PRIVATE_PATH = re.compile(
    r"/(?:Users|home|Volumes|private/var/folders)/[^\s/]+"
    r"|[a-z]:[\\/](?:Users|Documents and Settings)[\\/]",
    re.IGNORECASE,
)


def repository_files():
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    )
    return {Path(name.decode("utf-8")) for name in names.split(b"\0") if name}


def public_text(path):
    if path.suffix.lower() == ".pdf":
        pdf = PdfReader(path)
        pages = [page.extract_text() for page in pdf.pages]
        if not any(page.strip() for page in pages):
            raise ValueError("PDF has no extractable text")
        metadata = [str(value) for value in (pdf.metadata or {}).values()]
        return "\n".join(pages + metadata)

    if path.suffix.lower() == ".png":
        with Image.open(path) as image:
            image.verify()
            return "\n".join(value for value in image.info.values() if isinstance(value, str))

    return path.read_text(encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", type=Path, help="also scan these files or directories")
    args = parser.parse_args()

    files = repository_files()
    for path in args.paths:
        if not path.exists():
            parser.error(f"path does not exist: {path}")
        if path.is_dir():
            files.update(child for child in path.rglob("*") if child.is_file())
        else:
            files.add(path)

    cjk_count = 0
    private_path_count = 0
    for path in sorted(files):
        if path.is_symlink():
            parser.error(f"public file is a symlink: {path}")
        try:
            contents = public_text(path)
        except (OSError, ValueError) as exc:
            parser.error(f"cannot read {path}: {exc}")

        path_label = path.name if path.is_absolute() else str(path)
        text = f"{path_label}\n{contents}"
        cjk = len(CJK.findall(text))
        private_paths = len(PRIVATE_PATH.findall(text))
        if cjk or private_paths:
            print(f"{path_label}: {cjk} CJK characters, {private_paths} private path matches")
        cjk_count += cjk
        private_path_count += private_paths

    print(
        f"Public text scan: {len(files)} files, {cjk_count} CJK characters, "
        f"{private_path_count} private path matches"
    )
    return bool(cjk_count or private_path_count)


if __name__ == "__main__":
    raise SystemExit(main())
