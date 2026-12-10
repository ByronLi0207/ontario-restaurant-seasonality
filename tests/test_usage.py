import csv
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GUIDES = (ROOT / "README.md", ROOT / "docs/usage.md")


def test_online_chart_data_links_open_markdown():
    chart_data = ROOT / "examples/chart-data.md"
    assert chart_data.is_file()
    for guide in GUIDES:
        links = re.findall(r"\[chart data\]\(([^)]+)\)", guide.read_text(encoding="utf-8"))
        assert [(guide.parent / link).resolve() for link in links] == [chart_data], guide.name


def test_trading_days_examples_run_without_report_dependencies():
    for guide in GUIDES:
        line = next(line for line in guide.read_text(encoding="utf-8").splitlines()
                    if "data_report.pos_budget examples/pos-trading-days.csv" in line)
        command = shlex.split(line.split("`")[1] if "`" in line else line)
        assert command[:3] == ["python3", "-m", "data_report.pos_budget"], guide.name

        result = subprocess.run([sys.executable, "-S", *command[1:]], cwd=ROOT,
                                capture_output=True, text=True, check=True)
        rows = list(csv.DictReader(result.stdout.splitlines()))
        assert len(rows) == 12
        assert rows[1]["status"] == "historical_closed|ontario_fallback"


def test_separate_schedule_example_matches_the_inline_plan():
    guide = (ROOT / "docs/usage.md").read_text(encoding="utf-8")
    lines = guide.splitlines()
    inline = next(line for line in lines
                  if line.startswith("python3 -m data_report.pos_budget examples/pos-trading-days.csv"))
    example = guide.split("### Make a separate opening schedule", 1)[1]
    separate = next(line for line in example.splitlines()
                    if line.startswith("python3 -m data_report.pos_budget"))
    assert "--planned-days examples/pos-planned-days.csv" in separate

    results = [subprocess.run([sys.executable, "-S", *shlex.split(line)[1:]], cwd=ROOT,
                              capture_output=True, text=True, check=True)
               for line in (inline, separate)]
    assert results[0].stdout == results[1].stdout
    assert results[0].stderr == results[1].stderr
    assert len(results[1].stdout.splitlines()) == 13


def test_austin_case_runs_from_a_separate_directory(tmp_path):
    case = (ROOT / "docs/case-austin-receipts.md").read_text(encoding="utf-8")
    run = case.split("## Run the budget", 1)[1].split("```sh\n", 1)[1]
    command = shlex.split(run.split(" > ", 1)[0].replace("\\\n", " "))
    assert command[:4] == ["PYTHONPATH=../ontario-restaurant-seasonality", "python3", "-m", "data_report.pos_budget"]
    shutil.copyfile(ROOT / "examples" / command[4], tmp_path / command[4])
    result = subprocess.run(
        [sys.executable, "-S", *command[2:]], cwd=tmp_path,
        env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True, text=True, check=True,
    )

    expected = case.split("```csv\n", 1)[1].split("```", 1)[0]
    assert result.stdout == expected
    assert result.stderr == ""


def test_multi_location_example_matches_the_guide(tmp_path):
    guide = (ROOT / "docs/usage.md").read_text(encoding="utf-8")
    section = guide.split("## Budget several stores\n", 1)[1].split("\n## ", 1)[0]
    command = shlex.split(section.split("```sh\n", 1)[1].split("```", 1)[0])
    assert command[:3] == ["python3", "-m", "data_report.pos_budget"]
    (tmp_path / "examples").mkdir()
    for name in (command[3], command[-1]):
        shutil.copyfile(ROOT / name, tmp_path / name)
    result = subprocess.run(
        [sys.executable, "-S", *command[1:]], cwd=tmp_path,
        env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True, text=True, check=True,
    )

    expected_stdout = section.split("```text\n", 1)[1].split("```", 1)[0]
    # Windows prints the output path with a backslash.
    assert result.stdout.replace("\\", "/") == expected_stdout
    assert result.stderr == ""
    monthly_excerpt, annual_excerpt = re.findall(r"```csv\n(.*?)```", section, re.DOTALL)
    monthly = (tmp_path / "output/location-budget.csv").read_text(encoding="utf-8-sig")
    annual = (tmp_path / "output/location-budget-annual.csv").read_text(encoding="utf-8-sig")
    assert monthly.startswith(monthly_excerpt)
    assert annual.startswith(annual_excerpt)


def test_budget_comparison_readme_runs_and_matches_the_guide(tmp_path):
    readme, guide = [path.read_text(encoding="utf-8") for path in GUIDES]
    section = guide.split("## Compare two budgets for approval\n", 1)[1].split("\n## ", 1)[0]
    readme_row = next(line for line in readme.splitlines() if "--compare-with" in line)
    command_text = section.split("```sh\n", 1)[1].split("\n```", 1)[0]
    assert readme_row.split("`")[1] == command_text
    command = shlex.split(command_text)
    (tmp_path / "examples").mkdir()
    for name in (command[3], command[5]):
        shutil.copyfile(ROOT / name, tmp_path / name)
    result = subprocess.run(
        [sys.executable, "-S", *command[1:]], cwd=tmp_path,
        env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True, text=True, check=True,
    )

    expected_stdout = section.split("```text\n", 1)[1].split("```", 1)[0]
    assert result.stdout.replace("\\", "/") == expected_stdout
    assert result.stderr == ""
    expected_csv = section.split("```csv\n", 1)[1].split("```", 1)[0]
    comparison = (tmp_path / "output/location-budget-comparison.csv").read_text(encoding="utf-8-sig")
    assert comparison.startswith(expected_csv)
