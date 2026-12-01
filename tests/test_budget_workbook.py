import csv
from fractions import Fraction
from pathlib import Path
from shutil import copyfile
import subprocess
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from data_report.__main__ import SNAPSHOT_DIRECTORY
from data_report.analysis import analyze
from data_report.budget import allocate_annual_budget, annual_budget_shares
from data_report.data import load_snapshot
from scripts.build_budget_workbook import (
    _strings, _value, benchmark_cells, check_workbook, find_libreoffice,
    rebuild_workbook, refresh_workbook,
)


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
WORKBOOK = EXAMPLES / "annual-budget.xlsx"
NS = {"sheet": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
TAG = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _sheet_cells(path, index):
    with ZipFile(path) as archive:
        sheet = ET.fromstring(archive.read(f"xl/worksheets/sheet{index}.xml"))
    return {cell.attrib["r"]: cell for cell in sheet.findall(".//sheet:c", NS)}


def _values(path):
    with ZipFile(path) as workbook:
        strings = _strings(workbook)
    return {address: _value(cell, strings) for address, cell in _sheet_cells(path, 1).items()}


def _edit_workbook(path, edits):
    """Change raw input cells to simulate a paste that bypasses validation."""
    with ZipFile(WORKBOOK) as original, ZipFile(path, "w") as output:
        for member in original.infolist():
            content = original.read(member)
            if member.filename == "xl/worksheets/sheet1.xml":
                sheet = ET.fromstring(content)
                for cell in sheet.iter(f"{TAG}c"):
                    address = cell.attrib["r"]
                    cached = cell.find("sheet:v", NS)
                    if address in edits:
                        value = edits[address]
                        cell.set("t", "str" if isinstance(value, str) else "n")
                        if value is not None:
                            if cached is None:
                                cached = ET.SubElement(cell, f"{TAG}v")
                            cached.text = str(value)
                        elif cached is not None:
                            cell.remove(cached)
                    elif cached is not None and cell.find("sheet:f", NS) is not None:
                        cell.remove(cached)
                content = ET.tostring(sheet, encoding="utf-8", xml_declaration=True)
            output.writestr(member, content)


@pytest.fixture
def libreoffice():
    office = find_libreoffice()
    if office is None:
        pytest.skip("LibreOffice is required for workbook recalculation")
    return office


@pytest.fixture
def office_recalculation(libreoffice, tmp_path):
    output = tmp_path / "recalculated"
    output.mkdir()

    def recalculate(edits_by_name):
        inputs = []
        for name, edits in edits_by_name.items():
            path = tmp_path / f"{name}.xlsx"
            _edit_workbook(path, edits)
            inputs.append(path)
        subprocess.run([
            libreoffice, f"-env:UserInstallation={(tmp_path / 'office-profile').as_uri()}",
            "--headless", "--convert-to", "xlsx", "--outdir", str(output),
            *map(str, inputs),
        ], check=True, capture_output=True, text=True, timeout=60)
        return {path.stem: _values(output / path.name) for path in inputs}

    return recalculate


def test_workbook_matches_published_benchmark_and_default_budget():
    check_workbook(WORKBOOK, benchmark_cells(EXAMPLES))
    cells = _sheet_cells(WORKBOOK, 1)
    values = _values(WORKBOOK)
    assert values["B4"] == "960000"
    assert values["D4"] == "Full service"
    assert values["I4"] == "0"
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


def test_workbook_validates_days_open_using_the_record_year():
    with ZipFile(WORKBOOK) as workbook:
        root = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
    checks = {rule.attrib["sqref"]: rule
              for rule in root.findall("sheet:dataValidations/sheet:dataValidation", NS)}
    year = checks["B6"]
    assert year.findtext("sheet:formula1", namespaces=NS) == "1901"
    assert year.findtext("sheet:formula2", namespaces=NS) == "9998"
    for month, row in enumerate(range(9, 21), start=1):
        days = checks[f"C{row}"]
        assert days.attrib["type"] == "whole"
        assert days.attrib["showErrorMessage"] in {"1", "true"}
        assert days.attrib["errorStyle"] == "stop"
        assert days.findtext("sheet:formula1", namespaces=NS) == "0"
        assert days.findtext("sheet:formula2", namespaces=NS) == f"DAY(DATE($B$6,{month + 1},0))"


def test_office_recalculates_edited_budgets_for_both_formats(office_recalculation):
    cases = {
        "full_service": ("Full service", 893540, {8: (80974, 80973)}),
        "limited_service": ("Limited service", 2399251, {5: (212136, 212137), 6: (210669, 210668)}),
    }
    outputs = office_recalculation({series: {"D4": label, "B4": amount}
                                   for series, (label, amount, _) in cases.items()})
    snapshot = analyze(load_snapshot(SNAPSHOT_DIRECTORY).sales)
    with (EXAMPLES / "seasonal-profile.csv").open(newline="", encoding="utf-8") as file:
        profile = list(csv.DictReader(file))
    for series, (_, amount, month_examples) in cases.items():
        cells = outputs[series]
        allocations = {month: int(cells[f"I{month + 8}"]) for month in range(1, 13)}
        assert sum(allocations.values()) == int(cells["G4"]) == int(cells["I21"]) == amount
        assert int(cells["I4"]) == 0

        weights = {int(row["month"]): Fraction(row["annual_budget_share"])
                   for row in profile if row["series"] == series}
        total_weight = sum(weights.values())
        rounded_shares = {month: value / total_weight for month, value in weights.items()}
        assert allocations == allocate_annual_budget(rounded_shares, amount)

        exact = allocate_annual_budget(annual_budget_shares(snapshot[series].monthly_profile), amount)
        assert sum(abs(allocations[month] - exact[month]) for month in exact) == 2
        assert {month: (allocations[month], exact[month]) for month in month_examples} == month_examples


def test_office_flags_pasted_days_and_recalculates_leap_years(office_recalculation):
    outputs = office_recalculation({
        "nonleap": {"B6": 2025, "C10": 29},
        "leap": {"B6": 2024, "C10": 29},
        "century": {"B6": 2100, "C10": 29},
        "invalid": {"B6": 2024, "C10": 31, "C12": 31, "C13": 0, "B14": 0,
                    "C14": 0, "C15": 0.5, "C16": "unknown", "C17": None,
                    "C18": -1, "C19": 30, "C20": 31},
        "invalid_year": {"B6": "unknown"},
    })
    for name in ("nonleap", "century"):
        assert outputs[name]["J10"] == "Max 28 days for this month"
        assert not outputs[name]["D10"]
        assert not outputs[name]["D21"]
    leap = outputs["leap"]
    assert not leap["J10"]
    assert float(leap["D10"]) == pytest.approx(62100 / 29)
    assert float(leap["D21"]) > 0

    invalid = outputs["invalid"]
    assert invalid["J10"] == "Max 29 days for this month"
    assert invalid["J12"] == "Max 30 days for this month"
    assert invalid["J13"] == "Positive sales with zero days open"
    for row in (15, 16, 18):
        assert invalid[f"J{row}"] == "Enter whole days of zero or more"
    assert invalid["J17"] == "Enter days open"
    for row in (10, 12, 13, 14, 15, 16, 17, 18, 21):
        assert not invalid[f"D{row}"]
    for row in (14, 19, 20):
        assert not invalid[f"J{row}"]
    assert not outputs["invalid_year"]["D9"]
    assert outputs["invalid_year"]["J9"] == "Check the POS record year"


def test_rebuild_creates_workbook_from_layout_and_updated_benchmark(tmp_path, libreoffice):
    target = tmp_path / "rebuilt-budget.xlsx"
    benchmark = benchmark_cells(EXAMPLES)
    benchmark["A3"] = "Seasonal profile for 2022-2025. Data retrieved 2026-12-02 (UTC)."
    benchmark["D6"] += 1

    rebuild_workbook(target, benchmark)

    check_workbook(target, benchmark)
    cells = _values(target)
    assert cells["B6"] == "2025"
    assert float(cells["H9"]) == pytest.approx(float(benchmark["D6"]))
    assert cells["I4"] == "0"
    assert cells["I21"] == "960000"
    assert not cells["J9"]
    assert _sheet_cells(target, 1)["J9"].find("sheet:f", NS) is not None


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
    copyfile(WORKBOOK, target)
    assert _sheet_cells(target, 2)["A3"].get("t") == "s"

    check_workbook(target, benchmark)
    benchmark["A3"] = "Seasonal profile for 2022-2025. Data retrieved 2026-12-02 (UTC)."
    assert refresh_workbook(target, benchmark)
    check_workbook(target, benchmark)
