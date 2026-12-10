"""Verify, refresh, or rebuild the editable budget workbook."""

import argparse
import csv
import json
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from shutil import which
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data_report.budget import allocate_annual_budget
from data_report.publication import release_directory


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TEMPLATE = Path(__file__).resolve().with_name("annual-budget.fods")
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
    source_dir = release_directory(source_dir)
    with (source_dir / "seasonal-profile.csv").open(encoding="utf-8-sig", newline="") as file:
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


def _whole_dollars(cells, strings, address, *, formula=False):
    cell = cells.get(address)
    if cell is not None and (not formula or cell.find(_tag("f")) is not None):
        try:
            value = Fraction(_value(cell, strings))
        except (TypeError, ValueError, ZeroDivisionError):
            pass
        else:
            if value >= 0 and value.denominator == 1:
                return int(value)
    raise ValueError(f"Workbook cell {address} needs a saved whole-dollar value. Recalculate and save the workbook.")


def _check_calculations(model, source, strings, expected):
    for sheet in (model, source):
        errors = [cell.get("r") for cell in sheet.iter(_tag("c")) if cell.get("t") == "e"]
        if errors:
            raise ValueError(f"Workbook contains formula errors in {', '.join(errors)}.")

    cells = _source_cells(model)
    format_name = _value(cells["D4"], strings) if "D4" in cells else None
    weight_column = {"full service": "B", "limited service": "C"}.get((format_name or "").casefold())
    if weight_column is None:
        raise ValueError("Workbook format in D4 is invalid.")
    budget = _whole_dollars(cells, strings, "B4")
    limit = _whole_dollars(cells, strings, "G5", formula=True)
    if budget > limit:
        raise ValueError("Workbook budget exceeds the input limit.")

    weights = {month: Fraction(expected[f"{weight_column}{month + 5}"]) for month in range(1, 13)}
    total = sum(weights.values())
    shares = {month: weight / total for month, weight in weights.items()}
    planned = allocate_annual_budget(shares, budget)
    for month, amount in planned.items():
        cell = f"I{month + 8}"
        if _whole_dollars(cells, strings, cell, formula=True) != amount:
            raise ValueError(f"Workbook allocation in {cell} differs from its rounded benchmark weights.")
    for cell, expected_value in (("G4", budget), ("I4", 0), ("I21", budget)):
        if _whole_dollars(cells, strings, cell, formula=True) != expected_value:
            raise ValueError(f"Workbook budget does not reconcile in {cell}.")


def check_workbook(target, expected, *, verify_calculations=False):
    with ZipFile(target) as archive:
        source = ET.fromstring(archive.read(SOURCE))
        strings = _strings(archive)
        if _differences(source, strings, expected):
            raise ValueError("Workbook benchmark differs from the exported profile. Run with --refresh.")
        if verify_calculations:
            model = ET.fromstring(archive.read(MODEL))
            _check_calculations(model, source, strings, expected)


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


def find_libreoffice(executable=None):
    if executable is not None:
        found = which(executable)
        if found is None:
            raise ValueError("The supplied LibreOffice command is not executable.")
        return found
    executable = which("libreoffice") or which("soffice")
    mac_executable = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    if executable is None and mac_executable.is_file():
        executable = str(mac_executable)
    return executable


def _convert_to_xlsx(executable, profile, source, directory):
    directory.mkdir()
    conversion = subprocess.run([
        executable, f"-env:UserInstallation={profile.as_uri()}",
        "--headless", "--convert-to", "xlsx", "--outdir", str(directory), str(source),
    ], capture_output=True, text=True, timeout=60)
    result = directory / source.with_suffix(".xlsx").name
    if conversion.returncode or not result.is_file():
        raise ValueError(f"LibreOffice could not export {source.name}: {conversion.stderr.strip()}")
    return result


def rebuild_workbook(target, expected, *, executable=None):
    """Build a standalone XLSX from the flat OpenDocument source and benchmark exports."""
    executable = find_libreoffice(executable)
    if executable is None:
        raise ValueError("--rebuild requires LibreOffice Calc (libreoffice or soffice).")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent.resolve()) as directory:
        staging = Path(directory)
        profile = staging / "office-profile"
        candidate = _convert_to_xlsx(executable, profile, TEMPLATE, staging / "initial")
        if refresh_workbook(candidate, expected):
            candidate = _convert_to_xlsx(executable, profile, candidate, staging / "recalculated")
        check_workbook(candidate, expected, verify_calculations=True)
        candidate.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=EXAMPLES,
                        help="release pointer root, generation, or examples directory")
    parser.add_argument("--workbook", type=Path, default=EXAMPLES / "annual-budget.xlsx")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--refresh", action="store_true", help="update benchmark cells in place")
    action.add_argument("--rebuild", action="store_true", help="build a new workbook with LibreOffice Calc")
    parser.add_argument("--verify-calculations", action="store_true",
                        help="check saved formula values and budget reconciliation")
    parser.add_argument("--libreoffice", help="path or command for the LibreOffice executable used by --rebuild")
    args = parser.parse_args()
    if args.verify_calculations and args.refresh:
        parser.error("run --verify-calculations after recalculating and saving the refreshed workbook")
    if args.libreoffice and not args.rebuild:
        parser.error("--libreoffice requires --rebuild")
    try:
        expected = benchmark_cells(args.source_dir)
        if args.rebuild:
            rebuild_workbook(args.workbook, expected, executable=args.libreoffice)
            print(f"Rebuilt {args.workbook} from the source layout and exported profile.")
            return
        changed = args.refresh and refresh_workbook(args.workbook, expected)
        check_workbook(args.workbook, expected, verify_calculations=args.verify_calculations)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"{error}\n")
    if changed:
        print("Updated the benchmark. Open and save in a spreadsheet app to refresh formula values.")
    else:
        print("Verified the workbook benchmark against the exported profile.")
        if args.verify_calculations:
            print("Verified the saved workbook calculations and budget reconciliation.")


if __name__ == "__main__":
    main()
