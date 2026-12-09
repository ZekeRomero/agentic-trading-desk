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
    max_drawdown,
    performance_summary,
    sharpe_ratio,
    total_return,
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
