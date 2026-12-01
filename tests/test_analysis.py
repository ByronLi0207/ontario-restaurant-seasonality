import calendar
from fractions import Fraction
from statistics import mean

import pytest

from data_report.analysis import (
    analyze,
    latest_year_share_holdout,
    leave_one_year_out,
    month_extrema,
    rolling_share_holdouts,
)


YEARS = (2022, 2023, 2024, 2025)
SERIES = ("full_service", "limited_service")


@pytest.fixture
def sales():
    return {
        series: {
            (year, month): baseline
            for year in YEARS
            for month in range(1, 13)
        }
        for series, baseline in zip(SERIES, (10_000, 20_000))
    }


def test_constant_monthly_sales_produce_index_of_100(sales):
    result = analyze(sales)
    full = result["full_service"]
    limited = result["limited_service"]

    assert full.annual_totals[2022] == 120_000
    assert limited.annual_totals[2022] == 240_000
    assert set(full.monthly_index.values()) == {100.0}
    assert set(limited.monthly_index.values()) == {100.0}
    for summary in full.monthly_profile.values():
        assert (summary.minimum, summary.median, summary.maximum) == (100, 100, 100)


def test_profile_uses_median_and_observed_range_of_year_specific_indices(sales):
    full = sales["full_service"]
    for year, july_index in zip(YEARS, (80, 110, 130, 190)):
        full[year, 7] = july_index * 100
        full[year, 8] = (200 - july_index) * 100
    for month in range(1, 13):
        full[2025, month] *= 3

    result = analyze(sales)["full_service"]
    assert [result.monthly_index[year, 7] for year in YEARS] == pytest.approx(
        [80, 110, 130, 190]
    )
    summary = result.monthly_profile[7]
    assert (summary.minimum, summary.median, summary.maximum) == pytest.approx(
        (80, 120, 190)
    )
    assert mean(result.monthly_index[2025, month] for month in range(1, 13)) == 100


def test_calendar_day_index_is_flat_with_constant_daily_sales(sales):
    full = sales["full_service"]
    for year, month in full:
        full[year, month] = 100 * calendar.monthrange(year, month)[1]

    result = analyze(sales)["full_service"]
    assert result.annual_totals[2024] == 36_600
    assert result.annual_totals[2025] == 36_500
    assert result.monthly_index[2024, 2] == pytest.approx(95.0819672131)
    assert result.monthly_index[2025, 2] == pytest.approx(92.0547945205)
    assert set(result.daily_index.values()) == {100.0}
    assert result.daily_profile[2].median == 100


def test_daily_profile_uses_a_leap_year_specific_denominator(sales):
    result = analyze(sales)["full_service"]
    assert result.daily_index[2024, 2] == pytest.approx(105.1724137931)
    assert result.daily_index[2025, 2] == pytest.approx(108.6309523810)
    february = result.daily_profile[2]
    assert (february.minimum, february.median, february.maximum) == pytest.approx(
        (105.1724137931, 108.6309523810, 108.6309523810)
    )


def test_month_extrema_preserve_tied_months_in_calendar_order():
    ranking = month_extrema({4: 90.0, 3: 110.0, 2: 90.0, 1: 110.0})
    assert ranking.low == (2, 4)
    assert ranking.high == (1, 3)


def test_different_yearly_indices_can_have_the_same_exact_median(sales):
    full = sales["full_service"]
    pairs = ((10_100, 10_100), (10_300, 10_301), (10_702, 10_701), (10_900, 10_900))
    for year, (january, february) in zip(YEARS, pairs):
        full[year, 1] = january
        full[year, 2] = february
        full[year, 3] = 30_000 - january - february

    result = analyze(sales)["full_service"]
    medians = {month: summary.median for month, summary in result.monthly_profile.items()}

    assert month_extrema(medians).high == (1, 2)
    assert medians[1] == medians[2] == Fraction(10_501, 100)


def test_omitting_a_year_can_reverse_the_median_rank(sales):
    full = sales["full_service"]
    # Opposite changes in July and August keep the annual denominator fixed.
    for year, july_index in zip(YEARS, (103, 103, 88, 81)):
        full[year, 7] = july_index * 100
        full[year, 8] = (200 - july_index) * 100
    result = analyze(sales)["full_service"]
    checks = leave_one_year_out(result.monthly_index)

    assert month_extrema({m: v.median for m, v in result.monthly_profile.items()}).high == (8,)
    assert tuple(checks) == YEARS
    for year in (2022, 2023):
        assert checks[year].low == (7,)
        assert checks[year].high == (8,)
    for year in (2024, 2025):
        assert checks[year].low == (8,)
        assert checks[year].high == (7,)


def test_rolling_share_holdouts_fit_only_years_before_each_test_year(sales):
    full = sales["full_service"]
    for year, january in zip(YEARS, (10_000, 13_000, 15_000, 12_000)):
        full[year, 1] = january
        full[year, 2] = 20_000 - january

    result = analyze(sales)["full_service"]
    metrics = rolling_share_holdouts(result)

    assert tuple(metrics) == (2024, 2025)
    assert metrics[2024].seasonal_mae_pp == Fraction(35, 72)
    assert metrics[2024].prior_year_mae_pp == Fraction(5, 18)
    assert metrics[2025].seasonal_mae_pp == Fraction(5, 36)
    assert metrics[2025].prior_year_mae_pp == Fraction(5, 12)
    assert metrics[2025].equal_month_mae_pp == Fraction(5, 18)
    assert latest_year_share_holdout(result) == metrics[2025]


def test_rolling_calendar_baseline_uses_days_in_each_held_out_year(sales):
    full = sales["full_service"]
    for year, month in full:
        full[year, month] = 100 * calendar.monthrange(year, month)[1]

    metrics = rolling_share_holdouts(analyze(sales)["full_service"])
    february_gap = Fraction(29, 366) - Fraction(28, 365)
    # In prior-year shares the months other than February have the same
    # combined absolute gap as February, because each year sums to one.
    prior_error = 100 * 2 * february_gap / 12
    for result in metrics.values():
        assert result.calendar_day_mae_pp == 0
        assert result.prior_year_mae_pp == prior_error


def test_share_holdout_normalizes_years_and_median_weights(sales):
    full = sales["full_service"]
    for peak_month, year in enumerate(YEARS[:-1], start=1):
        for month in (1, 2, 3):
            full[year, month] = 12_000 if month == peak_month else 9_000
        for month in range(1, 13):
            full[year, month] *= peak_month

    metrics = latest_year_share_holdout(analyze(sales)["full_service"])

    # On a common sales scale, the first three medians are 9,000.
    # The other nine are 10,000, so the weights use a denominator of 117,000.
    assert metrics.seasonal_mae_pp == Fraction(25, 78)
    assert metrics.equal_month_mae_pp == 0


@pytest.mark.parametrize("invalid_value", [True, 0, -3, "10000", 10000.0, None])
def test_rejects_nonpositive_or_noninteger_sales(sales, invalid_value):
    sales["full_service"][2022, 1] = invalid_value
    with pytest.raises(ValueError, match=r"full_service.*2022-01.*positive integer"):
        analyze(sales)


@pytest.mark.parametrize("unexpected_period", [(2022, 13), (2026, 1), (2022, True), "2022-01"])
def test_rejects_unexpected_or_invalid_periods(sales, unexpected_period):
    full = sales["full_service"]
    del full[2022, 1]
    full[unexpected_period] = 100
    with pytest.raises(ValueError, match=r"full_service.*period"):
        analyze(sales)


def test_rejects_missing_month(sales):
    del sales["limited_service"][2024, 9]
    with pytest.raises(ValueError, match=r"limited_service.*missing.*2024-09"):
        analyze(sales)


def test_rejects_missing_or_extra_series(sales):
    del sales["limited_service"]
    sales["all_food_services"] = sales["full_service"]
    with pytest.raises(ValueError, match=r"full_service and limited_service"):
        analyze(sales)
