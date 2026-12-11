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


def test_ontario_budget_guide_explains_the_default_and_prior_year():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Write an Ontario budget CSV\n", 1)[1].split("\n## ", 1)[0]
    guidance = " ".join(section.split())

    assert "multi-year benchmark" in guidance
    assert "latest provincial sales pattern" in guidance and "`--prior-year`" in guidance
    assert "too few to establish either method as the better default" in guidance
    assert "(docs/usage.md#interpret-the-ontario-backtest)" in guidance

    guide = (ROOT / "docs/usage.md").read_text(encoding="utf-8")
    backtest = guide.split("### Interpret the Ontario backtest\n", 1)[1].split("\n## ", 1)[0]
    assert "2022 and 2023" in backtest and "median is their average" in backtest
    assert "January 2022 indoor dining restrictions" in backtest
    assert "an equal split across months" in backtest
    assert "two years (2024 and 2025) and two restaurant formats" in backtest
    assert "percentage points over the seasonal split for limited-service restaurants in 2025" in backtest


def test_trading_day_schedules_match_without_report_dependencies():
    guide = (ROOT / "docs/usage.md").read_text(encoding="utf-8")
    lines = guide.splitlines()
    inline = next(line for line in lines
                  if line.startswith("python3 -m data_report.pos_budget examples/pos-trading-days.csv"))
    example = guide.split("### Make a separate opening schedule", 1)[1]
    separate = next(line for line in example.splitlines()
                    if line.startswith("python3 -m data_report.pos_budget"))
    assert "--planned-days examples/pos-planned-days.csv" in separate

    results = []
    for line in (inline, separate):
        command = shlex.split(line)
        assert command[:3] == ["python3", "-m", "data_report.pos_budget"]
        results.append(subprocess.run([sys.executable, "-S", *command[1:]], cwd=ROOT,
                                      env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                      capture_output=True, encoding="utf-8", check=True))
    inline_result, separate_result = results
    assert inline_result.stdout == separate_result.stdout
    assert inline_result.stderr == separate_result.stderr
    rows = list(csv.DictReader(inline_result.stdout.splitlines()))
    assert len(rows) == 12
    assert rows[1]["status"] == "historical_closed|ontario_fallback"


def test_austin_case_runs_from_a_separate_directory(tmp_path):
    case = (ROOT / "docs/case-austin-receipts.md").read_text(encoding="utf-8")
    run = case.split("## Run the budget", 1)[1].split("```sh\n", 1)[1]
    command = shlex.split(run.split(" > ", 1)[0].replace("\\\n", " "))
    assert command[:4] == ["PYTHONPATH=../ontario-restaurant-seasonality", "python3", "-m", "data_report.pos_budget"]
    shutil.copyfile(ROOT / "examples" / command[4], tmp_path / command[4])
    result = subprocess.run(
        [sys.executable, "-S", *command[2:]], cwd=tmp_path,
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8"),
        capture_output=True, encoding="utf-8", check=True,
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
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8"),
        capture_output=True, encoding="utf-8", check=True,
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


def test_budget_comparison_example_matches_the_guide(tmp_path):
    guide = (ROOT / "docs/usage.md").read_text(encoding="utf-8")
    section = guide.split("## Compare two budgets for approval\n", 1)[1].split("\n## ", 1)[0]
    command_text = section.split("```sh\n", 1)[1].split("\n```", 1)[0]
    command = shlex.split(command_text)
    (tmp_path / "examples").mkdir()
    for name in (command[3], command[5]):
        shutil.copyfile(ROOT / name, tmp_path / name)
    result = subprocess.run(
        [sys.executable, "-S", *command[1:]], cwd=tmp_path,
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8"),
        capture_output=True, encoding="utf-8", check=True,
    )

    expected_stdout = section.split("```text\n", 1)[1].split("```", 1)[0]
    assert result.stdout.replace("\\", "/") == expected_stdout
    assert result.stderr == ""
    expected_csv = section.split("```csv\n", 1)[1].split("```", 1)[0]
    comparison = (tmp_path / "output/location-budget-comparison.csv").read_text(encoding="utf-8-sig")
    assert comparison == expected_csv


def test_budget_revision_and_approval_examples_match_the_guide(tmp_path):
    guide = (ROOT / "docs/usage.md").read_text(encoding="utf-8")
    section = guide.split("## Revise a budget after month close\n", 1)[1].split("\n## ", 1)[0]
    commands = re.findall(r"```sh\n(.*?)```", section, re.DOTALL)
    console = re.findall(r"```text\n(.*?)```", section, re.DOTALL)
    assert len(commands) == len(console) == 2
    (tmp_path / "examples").mkdir()
    for command_text, expected in zip(commands, console):
        command = shlex.split(command_text)
        assert command[:3] == ["python3", "-m", "data_report.pos_budget"]
        for filename in (arg for arg in command if arg.startswith("examples/")):
            shutil.copyfile(ROOT / filename, tmp_path / filename)
        result = subprocess.run(
            [sys.executable, "-S", *command[1:]], cwd=tmp_path,
            env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8"),
            capture_output=True, encoding="utf-8", check=True,
        )
        assert result.stdout.replace("\\", "/") == expected
        assert result.stderr == ""

    monthly_excerpt, annual_excerpt = re.findall(r"```csv\n(.*?)```", section, re.DOTALL)
    monthly = (tmp_path / "output/location-budget-revision.csv").read_text(encoding="utf-8-sig")
    annual = (tmp_path / "output/location-budget-revision-annual.csv").read_text(encoding="utf-8-sig")
    assert monthly.startswith(monthly_excerpt)
    assert annual == annual_excerpt
