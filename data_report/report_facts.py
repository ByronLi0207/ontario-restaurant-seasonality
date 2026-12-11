"""Exact quantities and source wording shared by the report formats."""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from statistics import median
from typing import Optional

from .analysis import MONTHS, YEARS, MonthExtrema, MonthSummary, SeriesAnalysis, month_extrema


ATTRIBUTION = (
    "Adapted from Statistics Canada, Monthly survey of food services and drinking places "
    "(Table 21-10-0019-01), January 2022 to December 2025. "
    "This does not constitute an endorsement by Statistics Canada of this product."
)
EXAMPLE_MONTHLY_BASELINE_CAD = 80_000
LABELS = {"full_service": "Full-service", "limited_service": "Limited-service"}
OBSERVED_RANGE_CAVEAT = (
    "The observed range describes the four study years. "
    "It gives no calibrated coverage for future sales."
)
WITHIN_YEAR_CAVEAT = "Annual scaling retains within-year shifts such as the January 2022 drop."


def format_decimal(value, places=1):
    return f"{float(round(value, places)):.{places}f}"


def profile_extrema(profile: Mapping[int, MonthSummary]) -> MonthExtrema:
    return month_extrema({month: cell.median for month, cell in profile.items()})


def nominal_sales_leaders(result: SeriesAnalysis) -> tuple[int, ...]:
    medians = {month: median(Fraction(result.sales[year, month]) for year in YEARS)
               for month in MONTHS}
    return month_extrema(medians).high


@dataclass(frozen=True)
class MonthlyIndexLead:
    month: int
    runners: tuple[int, ...]
    gap: Fraction


def monthly_index_lead(result: SeriesAnalysis) -> Optional[MonthlyIndexLead]:
    """Compare a unique monthly-index leader with the next rank, retaining tied runners."""
    medians = {month: cell.median for month, cell in result.monthly_profile.items()}
    leaders = month_extrema(medians).high
    if len(leaders) != 1:
        return None
    leader = leaders[0]
    runners = month_extrema({month: value for month, value in medians.items() if month != leader}).high
    return MonthlyIndexLead(leader, runners, medians[leader] - medians[runners[0]])


def scenario_sales(index: Fraction) -> int:
    """Convert an unrounded index to sales in whole dollars for the illustrative month."""
    return round(EXAMPLE_MONTHLY_BASELINE_CAD * index / 100)


@dataclass(frozen=True)
class StressCase:
    month: int
    median_index: Fraction
    median_sales: int
    minimum_sales: int
    maximum_sales: int


def stress_cases(profile: Mapping[int, MonthSummary]) -> list[StressCase]:
    """Use the first calendar month at each extreme, listing a shared extreme once."""
    ranks = profile_extrema(profile)
    cases = []
    for month in dict.fromkeys((ranks.low[0], ranks.high[0])):
        cell = profile[month]
        cases.append(StressCase(month, cell.median, scenario_sales(cell.median),
                                scenario_sales(cell.minimum), scenario_sales(cell.maximum)))
    return cases
