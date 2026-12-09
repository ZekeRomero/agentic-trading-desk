"""Performance metrics against numbers worked out by hand."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from pipeline.backtest.metrics import (
    annualised_volatility,
    cagr,
    excess_summary,
    infer_periods_per_year,
    max_drawdown,
    performance_summary,
    regression_summary,
    relative_summary,
    sharpe_ratio,
    total_return,
    years_spanned,
)


def test_total_return() -> None:
    assert total_return(pd.Series([100.0, 90.0, 125.0])) == pytest.approx(0.25)


def test_cagr_of_quadrupling_in_two_years_is_one_hundred_percent() -> None:
    values = pd.Series(np.linspace(1.0, 4.0, 2 * 252 + 1))
    assert cagr(values) == pytest.approx(1.0)


def test_cagr_of_one_year_equals_total_return() -> None:
    values = pd.Series(np.linspace(100.0, 110.0, 253))
    assert cagr(values) == pytest.approx(0.10)


def test_cagr_with_custom_period_count() -> None:
    assert cagr(pd.Series([1.0, 1.1, 1.21]), periods_per_year=1) == pytest.approx(0.10)


def test_cagr_of_single_point_is_nan() -> None:
    assert math.isnan(cagr(pd.Series([1.0])))


def test_max_drawdown_known_series() -> None:
    values = pd.Series([100.0, 120.0, 90.0, 110.0, 80.0, 130.0])
    assert max_drawdown(values) == pytest.approx(80.0 / 120.0 - 1.0)


def test_max_drawdown_of_rising_series_is_zero() -> None:
    assert max_drawdown(pd.Series([1.0, 2.0, 3.0])) == 0.0


def test_annualised_volatility_known_series() -> None:
    returns = pd.Series([0.01, -0.01])
    assert annualised_volatility(returns) == pytest.approx(math.sqrt(0.0002) * math.sqrt(252))


def test_annualised_volatility_needs_two_returns() -> None:
    assert math.isnan(annualised_volatility(pd.Series([0.01])))


def test_sharpe_known_series() -> None:
    returns = pd.Series([0.02, 0.00])
    volatility = math.sqrt(0.0002) * math.sqrt(252)
    assert sharpe_ratio(returns) == pytest.approx(0.01 * 252 / volatility)


def test_sharpe_of_constant_returns_is_nan() -> None:
    assert math.isnan(sharpe_ratio(pd.Series([0.01, 0.01, 0.01])))


def test_performance_summary_is_consistent_with_parts() -> None:
    values = pd.Series([100.0, 120.0, 90.0, 110.0])
    summary = performance_summary(values)
    assert summary["total_return"] == pytest.approx(0.10)
    assert summary["max_drawdown"] == pytest.approx(-0.25)
    assert set(summary) == {
        "total_return",
        "cagr",
        "annualised_volatility",
        "sharpe",
        "max_drawdown",
    }


def test_excess_is_portfolio_minus_benchmark() -> None:
    portfolio = pd.Series([1.0, 1.1, 1.21])
    benchmark = pd.Series([1.0, 1.0, 1.1])
    excess = excess_summary(portfolio, benchmark)
    assert excess["excess_total_return"] == pytest.approx(0.11)
    assert excess["excess_cagr"] == pytest.approx(cagr(portfolio) - cagr(benchmark))


def test_excess_requires_matching_dates() -> None:
    with pytest.raises(ValueError, match="same dates"):
        excess_summary(pd.Series([1.0, 1.1]), pd.Series([1.0, 1.1, 1.2]))


def _compounding(dates: pd.DatetimeIndex, yearly_rate: float) -> pd.Series:
    """A value series growing at exactly `yearly_rate` per 365.25 calendar days."""
    years = (dates - dates[0]).days / 365.25
    return pd.Series((1.0 + yearly_rate) ** years, index=dates)


def test_cagr_of_a_weekly_series_uses_dates_not_row_count() -> None:
    weekly = _compounding(pd.date_range("2015-01-02", periods=261, freq="W-FRI"), 0.10)
    assert cagr(weekly) == pytest.approx(0.10)
    assert performance_summary(weekly)["cagr"] == pytest.approx(0.10)


def test_cagr_of_a_daily_series_with_holes_uses_dates() -> None:
    days = pd.bdate_range("2018-01-01", "2020-12-31")
    assert cagr(_compounding(days[::3], 0.07)) == pytest.approx(0.07)


def test_years_spanned_counts_calendar_time_for_dates_and_rows_otherwise() -> None:
    dated = pd.Series(1.0, index=pd.to_datetime(["2020-01-01", "2020-07-01", "2021-01-01"]))
    assert years_spanned(dated) == pytest.approx(366 / 365.25)
    assert years_spanned(pd.Series([1.0] * 253)) == pytest.approx(1.0)


def test_periods_per_year_is_inferred_from_the_dates() -> None:
    weekly = pd.date_range("2015-01-02", periods=261, freq="W-FRI")
    assert infer_periods_per_year(weekly) == pytest.approx(260 / (260 * 7 / 365.25))
    assert infer_periods_per_year(pd.RangeIndex(10)) == 252
    assert infer_periods_per_year(weekly[:1]) == 252


def test_weekly_volatility_and_sharpe_are_scaled_by_weeks_not_trading_days() -> None:
    dates = pd.date_range("2015-01-02", periods=105, freq="W-FRI")
    returns = pd.Series([0.03, -0.01] * 52, index=dates[1:])
    weeks_per_year = 103 / ((dates[-1] - dates[1]).days / 365.25)
    assert weeks_per_year == pytest.approx(365.25 / 7)
    expected_volatility = returns.std(ddof=1) * math.sqrt(weeks_per_year)
    assert annualised_volatility(returns) == pytest.approx(expected_volatility)
    assert sharpe_ratio(returns) == pytest.approx(0.01 * weeks_per_year / expected_volatility)


def test_portfolio_twice_the_benchmark_has_beta_two_and_no_alpha() -> None:
    benchmark = pd.Series([0.01, -0.02, 0.03, 0.00, -0.01])
    stats = regression_summary(2.0 * benchmark, benchmark)
    assert stats["beta"] == pytest.approx(2.0)
    assert stats["alpha_annualised"] == pytest.approx(0.0, abs=1e-12)
    # The active return is the benchmark's own return, so the two ratios follow from it.
    tracking_error = benchmark.std(ddof=1) * math.sqrt(252)
    assert stats["tracking_error"] == pytest.approx(tracking_error)
    assert stats["information_ratio"] == pytest.approx(benchmark.mean() * 252 / tracking_error)


def test_constant_outperformance_is_all_alpha_with_beta_one() -> None:
    benchmark = pd.Series([0.01, -0.02, 0.03, 0.00, -0.01])
    stats = regression_summary(benchmark + 0.001, benchmark)
    assert stats["beta"] == pytest.approx(1.0)
    assert stats["alpha_annualised"] == pytest.approx(0.001 * 252)
    # The gap never varies, so there is no tracking error and the ratio is undefined.
    assert stats["tracking_error"] == pytest.approx(0.0, abs=1e-12)
    assert math.isnan(stats["information_ratio"])


def test_regression_with_known_slope_and_intercept() -> None:
    benchmark = pd.Series([-0.02, -0.01, 0.00, 0.01, 0.02])
    noise = pd.Series([0.001, -0.002, 0.002, -0.002, 0.001])  # sums to 0, uncorrelated with x
    stats = regression_summary(0.0005 + 0.5 * benchmark + noise, benchmark, periods_per_year=100)
    assert stats["beta"] == pytest.approx(0.5)
    assert stats["alpha_annualised"] == pytest.approx(0.05)


def test_regression_is_undefined_against_a_flat_benchmark_or_too_few_returns() -> None:
    flat = regression_summary(pd.Series([0.01, 0.02, 0.03]), pd.Series([0.0, 0.0, 0.0]))
    assert math.isnan(flat["beta"])
    assert math.isnan(flat["alpha_annualised"])
    short = regression_summary(pd.Series([0.01]), pd.Series([0.02]))
    assert all(math.isnan(value) for value in short.values())


def test_regression_requires_matching_dates() -> None:
    with pytest.raises(ValueError, match="same dates"):
        regression_summary(pd.Series([0.01, 0.02]), pd.Series([0.01, 0.02, 0.03]))


def test_relative_summary_regresses_daily_returns_of_the_two_value_series() -> None:
    days = pd.bdate_range("2020-01-01", periods=6)
    benchmark_returns = pd.Series([0.01, -0.02, 0.03, 0.00, -0.01], index=days[1:])
    benchmark = pd.Series(1.0, index=days[:1])
    benchmark = pd.concat([benchmark, (1.0 + benchmark_returns).cumprod()])
    portfolio = pd.concat([pd.Series(1.0, index=days[:1]), (1 + 2 * benchmark_returns).cumprod()])
    stats = relative_summary(portfolio, benchmark)
    assert set(stats) == {"beta", "alpha_annualised", "tracking_error", "information_ratio"}
    assert stats["beta"] == pytest.approx(2.0)
    assert stats["alpha_annualised"] == pytest.approx(0.0, abs=1e-9)
