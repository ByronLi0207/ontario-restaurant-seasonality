"""Render the portfolio cover from the committed release CSVs."""

import csv
from pathlib import Path

from figure_style import COLORS, SANS, finish, new_figure, style_axes


PORTFOLIO = Path(__file__).resolve().parent
EXAMPLES = PORTFOLIO.parents[1] / "examples"
MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def main():
    with (EXAMPLES / "seasonal-profile.csv").open(encoding="utf-8", newline="") as stream:
        monthly_medians = {
            (row["series"], int(row["month"])): float(row["monthly_median"])
            for row in csv.DictReader(stream)
        }
    months = range(1, 13)
    full_service = [monthly_medians["full_service", month] for month in months]
    limited_service = [monthly_medians["limited_service", month] for month in months]

    with (EXAMPLES / "annual-budget.csv").open(encoding="utf-8", newline="") as stream:
        february_budget = next(
            row for row in csv.DictReader(stream)
            if row["series"] == "full_service" and row["month"] == "02"
        )
    annual_total = int(february_budget["annual_budget_cad"])
    february_allocation = int(february_budget["allocated_cad"])

    fig, ax = new_figure(
        title=f"The full-service sales index was lowest in February at {full_service[1]:.1f}.",
        subtitle=(
            "Median monthly sales indices for Ontario restaurants, 2022–2025. "
            "An index of 100 is the same-year monthly average."
        ),
        title_chars=38,
        subtitle_chars=64,
    )
    style_axes(ax, grid_axis="y")
    ax.axhline(100, color=COLORS["neutral"], linewidth=1.0)
    ax.plot(months, limited_service, color=COLORS["muted"], linewidth=1.6, linestyle="--")
    ax.plot(months, full_service, color=COLORS["main"], linewidth=2.2)
    ax.plot(2, full_service[1], marker="o", color=COLORS["main"], markersize=5)

    for label, values, color in (
        ("Full-service", full_service, COLORS["main"]),
        ("Limited-service", limited_service, COLORS["dek"]),
    ):
        ax.annotate(
            label, (12, values[-1]), xytext=(7, 0), textcoords="offset points",
            va="center", color=color, fontsize=10.5, fontfamily=SANS,
        )
    ax.annotate(
        f"{full_service[1]:.1f}", (2, full_service[1]), xytext=(0, -10),
        textcoords="offset points", ha="center", va="top",
        color=COLORS["main"], fontsize=11, fontweight="bold", fontfamily=SANS,
        bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.8},
    )
    ax.set_xticks(months, MONTH_NAMES)
    ax.set_yticks(range(80, 121, 10))
    ax.set_xlim(0.65, 14.7)
    ax.set_ylim(74, 122)

    finish(
        fig,
        note=f"The sample CAD {annual_total:,} full-service plan assigns CAD {february_allocation:,} to February.",
        source="examples/seasonal-profile.csv and examples/annual-budget.csv, adapted from Statistics Canada table 21-10-0019-01.",
        credit="ByronLi0207/ontario-restaurant-seasonality",
        path=PORTFOLIO / "cover.png",
    )


if __name__ == "__main__":
    main()
