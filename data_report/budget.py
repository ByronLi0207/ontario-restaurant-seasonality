"""Allocate an annual sales budget using the monthly median index profile."""

from argparse import ArgumentTypeError
from collections.abc import Mapping
from fractions import Fraction

from .analysis import YEARS, MonthSummary, analyze_series
from .data import DEFAULT_REGION, load_regional_sales, load_snapshot


DEFAULT_ANNUAL_BUDGET_CAD = 960_000


def load_budget_benchmark(directory, series, region):
    """Return the sales profile, complete years, and release retrieval date."""
    if region == DEFAULT_REGION:
        dataset = load_snapshot(directory)
        sales, years, retrieved_on = dataset.sales[series], YEARS, dataset.provenance["retrieved_on"]
    else:
        sales, years, retrieved_on = load_regional_sales(directory, region, series)
    return analyze_series(series, sales, years), years, retrieved_on


def parse_annual_budget_cad(value: str) -> int:
    """Parse a command-line target in whole Canadian dollars."""
    try:
        return int(value)
    except ValueError as error:
        raise ArgumentTypeError(
            f"Enter the target in whole Canadian dollars, for example 1200000 (received {value!r})."
        ) from error


def annual_budget_shares(profile: Mapping[int, MonthSummary]) -> dict[int, Fraction]:
    """Normalize the exact monthly medians into shares of an annual budget."""
    total = sum(cell.median for cell in profile.values())
    return {month: cell.median / total for month, cell in profile.items()}


def allocate_annual_budget(shares: Mapping[int, Fraction], annual_budget_cad: int) -> dict[int, int]:
    """Allocate whole dollars by largest remainder, breaking ties by month."""
    if type(annual_budget_cad) is not int or annual_budget_cad < 0:
        raise ValueError("The annual budget must be a nonnegative amount in whole dollars.")
    if sum(shares.values()) != 1 or any(share < 0 for share in shares.values()):
        raise ValueError("Budget shares must be nonnegative and sum to 1.")

    quotas = {month: share * annual_budget_cad for month, share in shares.items()}
    allocation = {month: int(quota) for month, quota in quotas.items()}
    remaining = annual_budget_cad - sum(allocation.values())
    by_remainder = sorted(quotas, key=lambda month: (allocation[month] - quotas[month], month))
    for month in by_remainder[:remaining]:
        allocation[month] += 1
    return allocation
