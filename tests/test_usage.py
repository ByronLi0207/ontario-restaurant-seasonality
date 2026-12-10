import csv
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


def test_separate_schedule_example_preserves_existing_inputs(tmp_path, monkeypatch):
    guide = (ROOT / "docs/usage.md").read_text(encoding="utf-8")
    example = guide.split("### Make a separate opening schedule", 1)[1]
    script = example.split("<<'PYTHON'\n", 1)[1].split("\nPYTHON", 1)[0]
    examples = tmp_path / "examples"
    examples.mkdir()
    shutil.copyfile(ROOT / "examples/pos-trading-days.csv", examples / "pos-trading-days.csv")
    inputs = {
        "sales-days.csv": "month,net_sales_cad,days_open\n2025-01,51185.43,24\n",
        "plan.csv": "month,planned_days\n2027-01,23\n",
    }
    for name, content in inputs.items():
        (tmp_path / name).write_bytes(content.encode("utf-8"))
    for variable in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(variable, str(tmp_path))

    result = subprocess.run([sys.executable, "-S", "-"], input=script, cwd=tmp_path,
                            capture_output=True, text=True, check=True)

    for name, content in inputs.items():
        assert (tmp_path / name).read_bytes() == content.encode("utf-8"), name
    sample_dir = Path(result.stdout.strip())
    assert sample_dir.parent.resolve() == tmp_path.resolve()
    history = (sample_dir / "sales-days.csv").read_text(encoding="utf-8").splitlines()
    plan = (sample_dir / "plan.csv").read_text(encoding="utf-8").splitlines()
    assert len(history) == len(plan) == 13
    assert history[:2] == ["month,net_sales_cad,days_open", '2025-01,"$68,420.75",25']
    assert plan[:2] == ["month,planned_days", "2026-01,26"]
