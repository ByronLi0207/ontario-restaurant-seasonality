import csv
import re
import shlex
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
