import csv
from pathlib import Path
from shutil import copyfile
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from scripts.build_budget_workbook import benchmark_cells, check_workbook, refresh_workbook


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
WORKBOOK = EXAMPLES / "annual-budget.xlsx"
NS = {"sheet": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
TAG = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _sheet_cells(path, index):
    with ZipFile(path) as archive:
        sheet = ET.fromstring(archive.read(f"xl/worksheets/sheet{index}.xml"))
    return {cell.attrib["r"]: cell for cell in sheet.findall(".//sheet:c", NS)}


def test_workbook_matches_published_benchmark_and_default_budget():
    check_workbook(WORKBOOK, benchmark_cells(EXAMPLES))
    cells = _sheet_cells(WORKBOOK, 1)
    assert cells["B4"].findtext("sheet:v", namespaces=NS) == "960000"
    assert cells["D4"].findtext("sheet:v", namespaces=NS) == "Full service"
    assert cells["I4"].findtext("sheet:v", namespaces=NS) == "0"
    assert all(cell.get("t") != "e" for cell in cells.values())

    with (EXAMPLES / "annual-budget.csv").open(newline="", encoding="utf-8") as file:
        expected = [
            int(row["allocated_cad"])
            for row in csv.DictReader(file)
            if row["series"] == "full_service"
        ]
    assert [
        int(cells[f"I{row}"].findtext("sheet:v", namespaces=NS)) for row in range(9, 21)
    ] == expected
    assert all(cells[f"I{row}"].find("sheet:f", NS) is not None for row in range(9, 21))
    assert all(cells[f"B{row}"].find("sheet:f", NS) is None for row in range(9, 21))


def test_refresh_updates_benchmark_and_preserves_calculation_formulas(tmp_path):
    target = tmp_path / WORKBOOK.name
    copyfile(WORKBOOK, target)
    before = _sheet_cells(target, 1)
    benchmark = benchmark_cells(EXAMPLES)
    benchmark["D6"] += 1

    assert refresh_workbook(target, benchmark)
    check_workbook(target, benchmark)
    after = _sheet_cells(target, 1)
    for address in ("D9", "E9", "H9", "I9", "I21"):
        assert after[address].findtext("sheet:f", namespaces=NS) == (
            before[address].findtext("sheet:f", namespaces=NS)
        )
        assert after[address].find("sheet:v", NS) is None
    with ZipFile(target) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    assert workbook.find("sheet:calcPr", NS).get("fullCalcOnLoad") == "1"
    assert not refresh_workbook(target, benchmark)


def test_check_and_refresh_recognize_source_note_saved_as_shared_string(tmp_path):
    target = tmp_path / WORKBOOK.name
    benchmark = benchmark_cells(EXAMPLES)
    with ZipFile(WORKBOOK) as original, ZipFile(target, "w") as workbook:
        for member in original.infolist():
            content = original.read(member)
            if member.filename == "xl/worksheets/sheet2.xml":
                sheet = ET.fromstring(content)
                note = sheet.find('.//sheet:c[@r="A3"]', NS)
                note.set("t", "s")
                note.find("sheet:v", NS).text = "0"
                content = ET.tostring(sheet)
            elif member.filename == "xl/sharedStrings.xml":
                strings = ET.Element(f"{TAG}sst")
                item = ET.SubElement(strings, f"{TAG}si")
                ET.SubElement(item, f"{TAG}t").text = benchmark["A3"]
                content = ET.tostring(strings)
            workbook.writestr(member, content)

    check_workbook(target, benchmark)
    benchmark["A3"] = "Seasonal profile for 2022-2025. Data retrieved 2026-12-02 (UTC)."
    assert refresh_workbook(target, benchmark)
    check_workbook(target, benchmark)
