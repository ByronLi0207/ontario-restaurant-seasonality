import csv
from codecs import BOM_UTF8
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


def test_workbook_benchmark_accepts_utf8_bom_in_csv(tmp_path):
    name = "seasonal-profile.csv"
    (tmp_path / name).write_bytes(BOM_UTF8 + (EXAMPLES / name).read_bytes())
    copyfile(EXAMPLES / "provenance.json", tmp_path / "provenance.json")

    assert benchmark_cells(tmp_path) == benchmark_cells(EXAMPLES)


def test_workbook_matches_published_benchmark_and_default_budget():
    check_workbook(WORKBOOK, benchmark_cells(EXAMPLES), verify_calculations=True)
    cells = _sheet_cells(WORKBOOK, 1)
    values = _values(WORKBOOK)
    assert values["B4"] == "960000"
    assert values["D4"] == "Full service"
    assert values["I4"] == "0"
    assert values["I8"] == "Ontario budget (CAD)"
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


def test_workbook_reads_benchmarks_from_a_release_pointer(tmp_path):
    generation = tmp_path / "runs" / "report"
    generation.mkdir(parents=True)
    for name in ("seasonal-profile.csv", "provenance.json"):
        copyfile(EXAMPLES / name, generation / name)
    (tmp_path / "latest.json").write_text('{"generation":"runs/report"}', encoding="utf-8")
    assert benchmark_cells(tmp_path) == benchmark_cells(EXAMPLES)


@pytest.mark.parametrize("problem, message", [
    ("error", "formula errors in I9"),
    ("shifted", "allocation in I9 differs"),
    ("missing", "I9 needs a saved whole-dollar value"),
])
def test_workbook_audit_detects_invalid_calculations(tmp_path, problem, message):
    target = tmp_path / WORKBOOK.name
    with ZipFile(WORKBOOK) as source, ZipFile(target, "w") as workbook:
        for member in source.infolist():
            content = source.read(member)
            if member.filename == "xl/worksheets/sheet1.xml":
                sheet = ET.fromstring(content)
                cells = {cell.attrib["r"]: cell for cell in sheet.findall(".//sheet:c", NS)}
                first, second = cells["I9"], cells["I10"]
                if problem == "error":
                    first.set("t", "e")
                    first.find("sheet:v", NS).text = "#VALUE!"
                elif problem == "shifted":
                    # Preserve the annual sum to make sure the audit checks each month.
                    for cell, delta in ((first, 1), (second, -1)):
                        node = cell.find("sheet:v", NS)
                        node.text = str(int(node.text) + delta)
                else:
                    first.remove(first.find("sheet:v", NS))
                content = ET.tostring(sheet, encoding="utf-8", xml_declaration=True)
            workbook.writestr(member, content)

    with pytest.raises(ValueError, match=message):
        check_workbook(target, benchmark_cells(EXAMPLES), verify_calculations=True)


def test_workbook_validates_budget_format_and_days_open():
    with ZipFile(WORKBOOK) as workbook:
        root = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
    checks = {rule.attrib["sqref"]: rule
              for rule in root.findall("sheet:dataValidations/sheet:dataValidation", NS)}
    for address in ("B4", "D4"):
        rule = checks[address]
        assert rule.attrib["showErrorMessage"] in {"1", "true"}
        assert rule.attrib["errorStyle"] == "stop"
        assert rule.attrib["error"]
    assert checks["B4"].findtext("sheet:formula2", namespaces=NS) == "$G$5"
    assert checks["D4"].findtext("sheet:formula1", namespaces=NS) == '"Full service,Limited service"'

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
        "missing_year": {"B6": None},
        "closed_with_sales": {"C10": 0},
        "closed_without_sales": {"B10": 0, "C10": 0},
    })
    for name in ("nonleap", "century"):
        assert outputs[name]["J10"] == "Max 28 days for this month"
        assert not outputs[name]["C21"]
        assert not outputs[name]["D10"]
        assert not outputs[name]["D21"]
    leap = outputs["leap"]
    assert not leap["J10"]
    assert leap["C21"] == "314"
    assert float(leap["D10"]) == pytest.approx(62100 / 29)
    assert float(leap["D21"]) > 0

    invalid = outputs["invalid"]
    assert invalid["J10"] == "Max 29 days for this month"
    assert invalid["J12"] == "Max 30 days for this month"
    assert invalid["J13"] == "Positive sales with zero days open"
    for row in (15, 16, 18):
        assert invalid[f"J{row}"] == "Enter whole days of zero or more"
    assert invalid["J17"] == "Enter days open"
    assert not invalid["C21"]
    for row in (10, 12, 13, 14, 15, 16, 17, 18, 21):
        assert not invalid[f"D{row}"]
    for row in (14, 19, 20):
        assert not invalid[f"J{row}"]
    for name in ("invalid_year", "missing_year"):
        assert not outputs[name]["C21"]
        assert not outputs[name]["D9"]
        assert outputs[name]["J9"] == "Check the POS record year"
    assert outputs["closed_with_sales"]["J10"] == "Positive sales with zero days open"
    assert not outputs["closed_with_sales"]["C21"]
    assert not outputs["closed_without_sales"]["J10"]
    assert outputs["closed_without_sales"]["C21"] == "285"
    assert float(outputs["closed_without_sales"]["D21"]) == pytest.approx(906900 / 285)
    assert invalid["B21"] == "885800"
    assert invalid["E21"] == "1"


def test_office_withholds_all_pos_shares_after_an_invalid_sale_paste(office_recalculation):
    outputs = office_recalculation({
        "negative": {"B9": -1000},
        "missing": {"B9": None},
        "text": {"B9": "67200"},
        "zero": {"B9": 0},
        "zero_year": {f"B{row}": 0 for row in range(9, 21)},
    })
    for name, message in (
        ("negative", "Enter nonnegative POS sales"),
        ("missing", "Enter POS sales"),
        ("text", "Enter nonnegative POS sales"),
    ):
        cells = outputs[name]
        assert cells["J9"] == message
        assert cells["C21"] == "308"
        for address in ("B21", "D9", "D21", "E21"):
            assert not cells[address]
        for row in range(9, 21):
            assert not cells[f"E{row}"]
            assert not cells[f"G{row}"]
        assert float(cells["D10"]) == pytest.approx(62100 / 23)
        assert cells["F21"] == "1"
        assert cells["I21"] == "960000"

    assert not outputs["zero"]["J9"]
    assert outputs["zero"]["E9"] == "0"
    assert float(outputs["zero"]["G9"]) == pytest.approx(-6.98557131)
    assert outputs["zero"]["B21"] == "901800"
    assert outputs["zero"]["E21"] == "1"
    assert outputs["zero"]["I9"] == _values(WORKBOOK)["I9"]
    assert outputs["zero_year"]["B21"] == "0"
    assert not outputs["zero_year"]["E9"]
    assert not outputs["zero_year"]["G9"]


def test_office_flags_pasted_budget_and_format(office_recalculation):
    budget_limit = int(_values(WORKBOOK)["G5"])
    budget_error = "Enter whole dollars within the limit"
    format_error = "Select a listed restaurant format"
    invalid_cases = {
        "fractional_budget": ({"B4": 960000.5}, budget_error, ""),
        "above_limit": ({"B4": budget_limit + 1}, budget_error, ""),
        "missing_budget": ({"B4": None}, budget_error, ""),
        "text_budget": ({"B4": "960000"}, budget_error, ""),
        "unsupported_format": ({"D4": "Other"}, "", format_error),
        "missing_format": ({"D4": None}, "", format_error),
        "both_invalid": ({"B4": -1, "D4": "Other"}, budget_error, format_error),
    }
    outputs = office_recalculation({
        **{name: edits for name, (edits, _, _) in invalid_cases.items()},
        "zero_budget": {"B4": 0},
        "limit_budget": {"B4": budget_limit},
    })
    for name, (_, budget_message, format_message) in invalid_cases.items():
        cells = outputs[name]
        assert (cells["J4"] or "") == budget_message
        assert (cells["J5"] or "") == format_message
        assert cells["B21"] == "969000"
        assert cells["E21"] == "1"
        assert not cells["G4"]
        assert not cells["I4"]
        assert not cells["I21"]
        for row in range(9, 21):
            assert not cells[f"I{row}"]
        for row in range(29, 41):
            for column in "CDEFG":
                assert not cells[f"{column}{row}"]
        for address in ("C41", "F41", "G41"):
            assert not cells[address]
        if not format_message:
            assert cells["F21"] == "1"
            assert float(cells["H9"]) == pytest.approx(82.632481)
            assert float(cells["G9"]) == pytest.approx(-0.05058678987616)
        else:
            assert not cells["F21"]
            assert not cells["B41"]
            for row in range(9, 21):
                for column in "FGH":
                    assert not cells[f"{column}{row}"]
            for row in range(29, 41):
                assert not cells[f"B{row}"]

    for name, amount in (("zero_budget", 0), ("limit_budget", budget_limit)):
        cells = outputs[name]
        assert cells["G4"] == cells["I21"] == str(amount)
        assert sum(int(cells[f"I{row}"]) for row in range(9, 21)) == amount
        assert cells["I4"] == "0"
        assert not cells["J4"]
        assert not cells["J5"]


def test_rebuild_creates_workbook_from_layout_and_updated_benchmark(tmp_path, libreoffice):
    target = tmp_path / "rebuilt-budget.xlsx"
    benchmark = benchmark_cells(EXAMPLES)
    benchmark["A3"] = "Seasonal profile for 2022-2025. Data retrieved 2026-12-02 (UTC)."
    benchmark["D6"] += 1

    rebuild_workbook(target, benchmark, executable=libreoffice)

    check_workbook(target, benchmark, verify_calculations=True)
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
