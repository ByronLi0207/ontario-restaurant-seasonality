"""Build the Markdown chart companion from a completed report generation."""

import argparse
import json
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data_report.chart_data import render_chart_data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_root", type=Path, help="report directory containing latest.json")
    args = parser.parse_args()
    pointer = json.loads((args.output_root / "latest.json").read_text(encoding="utf-8"))
    generation = args.output_root / pointer["generation"]
    Path("examples/chart-data.md").write_text(render_chart_data(generation), encoding="utf-8")


if __name__ == "__main__":
    main()
