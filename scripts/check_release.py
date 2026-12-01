"""Compare a freshly staged report with the committed release examples."""

import argparse
import csv
import json
import sys
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile
from zlib import error as ZipDataError

from pypdf import PdfReader
from pypdf.errors import PyPdfError

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data_report.publication import release_directory


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
BUNDLE = "report-bundle.zip"
BUNDLED_ASSETS = ("seasonal-profile.png", "ontario-restaurant-seasonality.pdf", "summary.pdf")
RELEASE_FILES = (
    "annual-budget.csv", "chart-data.html", "chart-data.md", "monthly-sales.csv",
    "ontario-restaurant-seasonality.pdf", "provenance.json", "report.md",
    "seasonal-profile.csv", "seasonal-ranks.csv", "summary.pdf",
)
READ_ERRORS = (
    OSError, ValueError, PyPdfError, csv.Error, BadZipFile,
    ZipDataError, RuntimeError, KeyError, EOFError,
)


def pdf_content(data):
    pages = []
    for page in PdfReader(BytesIO(data)).pages:
        text = " ".join((page.extract_text() or "").split())
        targets = set()
        annotations = page["/Annots"] if "/Annots" in page else []
        for reference in annotations:
            annotation = reference.get_object()
            if "/A" in annotation and "/URI" in annotation["/A"]:
                targets.add(str(annotation["/A"]["/URI"]))
        pages.append((text, targets))
    return pages


def content(name, data):
    suffix = Path(name).suffix
    if suffix == ".pdf":
        return pdf_content(data)
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    if suffix == ".csv":
        return list(csv.reader(StringIO(text, newline=""), strict=True))
    if suffix == ".json":
        return json.dumps(json.loads(text), sort_keys=True)
    return text


def compare(name, read_staged, read_example):
    try:
        if content(name, read_staged(name)) != content(name, read_example(name)):
            return f"{name} differs from the committed example"
    except READ_ERRORS:
        return f"{name} could not be read in the staged or committed examples"
    return None


def bundle_differences(staged_path, example_path):
    with ZipFile(staged_path) as staged, ZipFile(example_path) as example:
        if sorted(staged.namelist()) != sorted(example.namelist()):
            yield f"{BUNDLE} has different member names"
            return
        for name in (*RELEASE_FILES, "normalized-sales.csv"):
            difference = compare(name, staged.read, example.read)
            if difference:
                yield f"{BUNDLE}/{difference}"

        # Each bundle must contain its own release's assets byte for byte.
        # Across releases, PDFs use the semantic comparison and CLI tests use
        # a raster tolerance for the chart.
        for path, archive, label in (
            (staged_path, staged, "staged release"),
            (example_path, example, "committed examples"),
        ):
            for name in BUNDLED_ASSETS:
                try:
                    matches = archive.read(name) == path.with_name(name).read_bytes()
                except READ_ERRORS:
                    yield f"{BUNDLE}/{name} or its standalone file could not be read in the {label}"
                    continue
                if not matches:
                    yield f"{BUNDLE}/{name} differs from its standalone file in the {label}"


def release_differences(staged, examples):
    staged = release_directory(staged)
    examples = release_directory(examples)

    def read_staged(name):
        return (staged / name).read_bytes()

    def read_example(name):
        return (examples / name).read_bytes()

    for name in RELEASE_FILES:
        difference = compare(name, read_staged, read_example)
        if difference:
            yield difference
    try:
        yield from bundle_differences(staged / BUNDLE, examples / BUNDLE)
    except READ_ERRORS:
        yield f"{BUNDLE} could not be read in the staged or committed examples"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staged", type=Path, help="directory containing the freshly staged release")
    parser.add_argument("--examples-dir", type=Path, default=EXAMPLES, help="committed examples directory")
    args = parser.parse_args()
    try:
        differences = list(release_differences(args.staged, args.examples_dir))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    if differences:
        for difference in differences:
            print(difference, file=sys.stderr)
        return 1
    print("Staged tables, documents and bundle contents match the committed examples.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
