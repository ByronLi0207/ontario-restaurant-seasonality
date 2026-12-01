"""Verify or refresh the benchmark inputs in the existing budget workbook."""

import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
BOOK = "xl/workbook.xml"
MODEL = "xl/worksheets/sheet1.xml"
SOURCE = "xl/worksheets/sheet2.xml"
STRINGS = "xl/sharedStrings.xml"
WEIGHT_SCALE = Decimal("10000000000")


def _tag(name):
    return f"{{{NS}}}{name}"


def benchmark_cells(source_dir):
    """Map the published profile and retrieval date to workbook source cells."""
    with (source_dir / "seasonal-profile.csv").open(encoding="utf-8", newline="") as file:
        rows = {(row["month"], row["series"]): row for row in csv.DictReader(file)}
    provenance = json.loads((source_dir / "provenance.json").read_text(encoding="utf-8"))
    cells = {
        "A3": f"Seasonal profile for 2022-2025. Data retrieved {provenance['retrieved_on']} (UTC).",
    }
    for month in range(1, 13):
        for name, weight_column, day_column in (
            ("full_service", "B", "D"),
            ("limited_service", "C", "E"),
        ):
            profile = rows[f"{month:02d}", name]
            cells[f"{weight_column}{month + 5}"] = Decimal(profile["annual_budget_share"]) * WEIGHT_SCALE
            cells[f"{day_column}{month + 5}"] = Decimal(profile["daily_median"])
    return cells


def _source_cells(sheet):
    return {cell.get("r"): cell for cell in sheet.iter(_tag("c"))}


def _strings(archive):
    if STRINGS not in archive.namelist():
        return []
    root = ET.fromstring(archive.read(STRINGS))
    return ["".join(node.text or "" for node in item.iter(_tag("t"))) for item in root]


def _value(cell, strings):
    if cell.get("t") == "inlineStr":
        return "".join(node.text or "" for node in cell.iter(_tag("t")))
    value = cell.findtext(_tag("v"))
    return strings[int(value)] if cell.get("t") == "s" else value


def _differences(sheet, strings, expected):
    cells = _source_cells(sheet)
    differences = {}
    for name, value in expected.items():
        if name not in cells:
            raise ValueError(f"Missing source cell {name} in the workbook template")
        actual = _value(cells[name], strings)
        if isinstance(value, Decimal) and actual is not None:
            actual = Decimal(actual)
        if actual != value:
            differences[name] = value
    return differences


def check_workbook(target, expected):
    with ZipFile(target) as archive:
        sheet = ET.fromstring(archive.read(SOURCE))
        if _differences(sheet, _strings(archive), expected):
            raise ValueError("Workbook benchmark differs from the exported profile. Run with --refresh.")


def refresh_workbook(target, expected):
    """Update the existing source tab and have the spreadsheet app recalculate."""
    with TemporaryDirectory(dir=target.parent) as staging:
        candidate = Path(staging) / target.name
        with ZipFile(target) as archive:
            source = ET.fromstring(archive.read(SOURCE))
            differences = _differences(source, _strings(archive), expected)
            if not differences:
                return False
            cells = _source_cells(source)
            for name, value in differences.items():
                cell = cells[name]
                inline = cell.find(_tag("is"))
                if inline is not None:
                    cell.remove(inline)
                node = cell.find(_tag("v"))
                if node is None:
                    node = ET.SubElement(cell, _tag("v"))
                numeric = isinstance(value, Decimal)
                cell.set("t", "n" if numeric else "str")
                node.text = format(value, "f") if numeric else value

            model = ET.fromstring(archive.read(MODEL))
            for cell in model.iter(_tag("c")):
                cached = cell.find(_tag("v"))
                if cell.find(_tag("f")) is not None and cached is not None:
                    cell.remove(cached)

            book = ET.fromstring(archive.read(BOOK))
            calc = book.find(_tag("calcPr"))
            if calc is None:
                calc = ET.SubElement(book, _tag("calcPr"))
            calc.set("calcMode", "auto")
            calc.set("fullCalcOnLoad", "1")

            ET.register_namespace("", NS)
            replacements = {SOURCE: source, MODEL: model, BOOK: book}
            with ZipFile(candidate, "w") as output:
                for member in archive.infolist():
                    element = replacements.get(member.filename)
                    contents = (archive.read(member) if element is None else
                                ET.tostring(element, encoding="utf-8", xml_declaration=True))
                    output.writestr(member, contents)
        candidate.replace(target)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=EXAMPLES, help="generation or examples directory")
    parser.add_argument("--workbook", type=Path, default=EXAMPLES / "annual-budget.xlsx")
    parser.add_argument("--refresh", action="store_true", help="update benchmark cells in place")
    args = parser.parse_args()
    expected = benchmark_cells(args.source_dir)
    changed = args.refresh and refresh_workbook(args.workbook, expected)
    check_workbook(args.workbook, expected)
    if changed:
        print("Updated the benchmark. Open and save in a spreadsheet app to refresh formula values.")
    else:
        print("Verified the workbook benchmark against the exported profile.")


if __name__ == "__main__":
    main()
