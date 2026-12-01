"""Descriptive seasonality for two Ontario restaurant sales series."""

from calendar import isleap, monthrange
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from statistics import median
from typing import Union


YEARS = (2022, 2023, 2024, 2025)
MONTHS = tuple(range(1, 13))
SERIES = ("full_service", "limited_service")
PERIODS = tuple((year, month) for year in YEARS for month in MONTHS)
_PERIOD_SET = frozenset(PERIODS)


@dataclass(frozen=True)
class MonthSummary:
    """Median and observed bounds across the four years."""

    median: Fraction
    minimum: Fraction
    maximum: Fraction


@dataclass(frozen=True)
class SeriesAnalysis:
    """Observed sales in CAD thousands and unrounded index summaries."""

    sales: dict[tuple[int, int], int]
    annual_totals: dict[int, int]
    monthly_index: dict[tuple[int, int], Fraction]
    daily_index: dict[tuple[int, int], Fraction]
    monthly_profile: dict[int, MonthSummary]
    daily_profile: dict[int, MonthSummary]


@dataclass(frozen=True)
class MonthExtrema:
    """Calendar months attaining the minimum and maximum, including ties."""

    low: tuple[int, ...]
    high: tuple[int, ...]


def month_extrema(values: Mapping[int, Union[Fraction, float]]) -> MonthExtrema:
    low = min(values.values())
    high = max(values.values())
    months = sorted(values)
    return MonthExtrema(
        low=tuple(month for month in months if values[month] == low),
        high=tuple(month for month in months if values[month] == high),
    )


def leave_one_year_out(index: Mapping[tuple[int, int], Fraction]) -> dict[int, MonthExtrema]:
    """Recompute median month ranks with each of the four study years omitted."""
    rankings = {}
    for omitted in YEARS:
        kept = [year for year in YEARS if year != omitted]
        medians = {month: median(index[year, month] for year in kept) for month in MONTHS}
        rankings[omitted] = month_extrema(medians)
    return rankings


def _calendar_profile(index: Mapping[tuple[int, int], Fraction]) -> dict[int, MonthSummary]:
    profile = {}
    for month in MONTHS:
        observations = [index[year, month] for year in YEARS]
        profile[month] = MonthSummary(
            median=median(observations), minimum=min(observations), maximum=max(observations)
        )
    return profile


def _validated_sales(
    series: str, values: Mapping[tuple[int, int], int]
) -> dict[tuple[int, int], int]:
    if not isinstance(values, Mapping):
        raise ValueError(f"{series}: expected a mapping of periods to sales")
    for period, value in values.items():
        if (
            not isinstance(period, tuple)
            or len(period) != 2
            or any(type(part) is not int for part in period)
            or period not in _PERIOD_SET
        ):
            raise ValueError(f"{series}: unexpected period {period!r}")
        if type(value) is not int or value <= 0:
            year, month = period
            raise ValueError(f"{series}: {year}-{month:02d} sales must be a positive integer")
    missing = [f"{year}-{month:02d}" for year, month in PERIODS if (year, month) not in values]
    if missing:
        raise ValueError(f"{series}: missing periods: {', '.join(missing)}")
    return {period: values[period] for period in PERIODS}


def analyze(sales: Mapping[str, Mapping[tuple[int, int], int]]) -> dict[str, SeriesAnalysis]:
    """Index each series to its own annual monthly or daily average, set to 100.

    Both series need all 48 months, with positive integer values in CAD thousands.
    An invalid grid raises ValueError rather than silently changing a denominator.
    Index calculations retain exact ratios so equal medians rank together.
    """
    if not isinstance(sales, Mapping) or set(sales) != set(SERIES):
        raise ValueError("Expected exactly the full_service and limited_service series")

    results = {}
    for series in SERIES:
        values = _validated_sales(series, sales[series])
        annual_totals = {year: sum(values[year, month] for month in MONTHS) for year in YEARS}
        monthly_index = {}
        daily_index = {}
        for (year, month), value in values.items():
            days_in_year = 366 if isleap(year) else 365
            days_in_month = monthrange(year, month)[1]
            monthly_index[year, month] = Fraction(100 * 12 * value, annual_totals[year])
            daily_index[year, month] = Fraction(
                100 * days_in_year * value, annual_totals[year] * days_in_month
            )
        results[series] = SeriesAnalysis(
            sales=values,
            annual_totals=annual_totals,
            monthly_index=monthly_index,
            daily_index=daily_index,
            monthly_profile=_calendar_profile(monthly_index),
            daily_profile=_calendar_profile(daily_index),
        )
    return results
