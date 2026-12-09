"""Performance numbers, each a small pure function that can be checked by hand."""

from __future__ import annotations

import math

import pandas as pd

TRADING_DAYS_PER_YEAR = 252


def total_return(values: pd.Series) -> float:
    """Growth from the first value to the last, as a fraction."""
    return float(values.iloc[-1] / values.iloc[0] - 1.0)


def years_spanned(values: pd.Series, periods_per_year: int = TRADING_DAYS_PER_YEAR) -> float:
    """Length of the series in years, counting the gaps between observations."""
    return (len(values) - 1) / periods_per_year


def cagr(values: pd.Series, periods_per_year: int = TRADING_DAYS_PER_YEAR) -> float:
    """Constant yearly growth rate that links the first value to the last."""
    years = years_spanned(values, periods_per_year)
    if years <= 0:
        return math.nan
    return float((values.iloc[-1] / values.iloc[0]) ** (1.0 / years) - 1.0)


def annualised_volatility(
    returns: pd.Series, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> float:
    """Sample standard deviation of periodic returns, scaled to a year."""
    if len(returns) < 2:
        return math.nan
    return float(returns.std(ddof=1) * math.sqrt(periods_per_year))


def sharpe_ratio(returns: pd.Series, periods_per_year: int = TRADING_DAYS_PER_YEAR) -> float:
    """Annualised mean return over annualised volatility, with a zero risk-free rate.

    The risk-free rate is left at zero so the number needs no outside data; it
    therefore flatters the result whenever cash yields something.
    """
    volatility = annualised_volatility(returns, periods_per_year)
    if math.isnan(volatility) or volatility == 0:
        return math.nan
    return float(returns.mean() * periods_per_year / volatility)


def max_drawdown(values: pd.Series) -> float:
    """Worst peak-to-trough fall, as a negative fraction (0.0 if the series never falls)."""
    return float((values / values.cummax() - 1.0).min())


def performance_summary(values: pd.Series) -> dict[str, float]:
    """The headline numbers for one value series."""
    returns = values.pct_change().iloc[1:]
    return {
        "total_return": total_return(values),
        "cagr": cagr(values),
        "annualised_volatility": annualised_volatility(returns),
        "sharpe": sharpe_ratio(returns),
        "max_drawdown": max_drawdown(values),
    }


def excess_summary(portfolio: pd.Series, benchmark: pd.Series) -> dict[str, float]:
    """Portfolio minus benchmark over the same dates; both must share an index."""
    if not portfolio.index.equals(benchmark.index):
        raise ValueError("portfolio and benchmark must cover the same dates")
    return {
        "excess_total_return": total_return(portfolio) - total_return(benchmark),
        "excess_cagr": cagr(portfolio) - cagr(benchmark),
    }
