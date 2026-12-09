"""Performance numbers, each a small pure function that can be checked by hand.

Time is measured from the dates on the series, not from the number of rows, so a
weekly series or a daily one with holes is annualised correctly. A series
without dates falls back to assuming `TRADING_DAYS_PER_YEAR` rows per year.
"""

from __future__ import annotations

import math

import pandas as pd

TRADING_DAYS_PER_YEAR = 252
DAYS_PER_YEAR = 365.25


def total_return(values: pd.Series) -> float:
    """Growth from the first value to the last, as a fraction."""
    return float(values.iloc[-1] / values.iloc[0] - 1.0)


def years_spanned(values: pd.Series, periods_per_year: float = TRADING_DAYS_PER_YEAR) -> float:
    """Calendar years from the first observation to the last.

    With a date index this is the number of days between the two dates over
    365.25, whatever the spacing of the rows. `periods_per_year` is used only
    when the index holds no dates; then every row is taken as one period.
    """
    index = values.index
    if isinstance(index, pd.DatetimeIndex):
        if len(index) < 2:
            return 0.0
        return (index[-1] - index[0]).days / DAYS_PER_YEAR
    return (len(values) - 1) / periods_per_year


def infer_periods_per_year(index: pd.Index, fallback: float = TRADING_DAYS_PER_YEAR) -> float:
    """Average number of observations per year, read off the dates.

    Returns `fallback` when the index holds no dates or spans no time, because
    then there is nothing to infer from.
    """
    if not isinstance(index, pd.DatetimeIndex) or len(index) < 2:
        return fallback
    years = (index[-1] - index[0]).days / DAYS_PER_YEAR
    return (len(index) - 1) / years if years > 0 else fallback


def cagr(values: pd.Series, periods_per_year: float = TRADING_DAYS_PER_YEAR) -> float:
    """Constant yearly growth rate that links the first value to the last.

    The time between them comes from `years_spanned`, so `periods_per_year`
    matters only for a series without dates.
    """
    years = years_spanned(values, periods_per_year)
    if years <= 0:
        return math.nan
    return float((values.iloc[-1] / values.iloc[0]) ** (1.0 / years) - 1.0)


def annualised_volatility(returns: pd.Series, periods_per_year: float | None = None) -> float:
    """Sample standard deviation of periodic returns, scaled to a year.

    `periods_per_year` defaults to the frequency inferred from the dates of
    `returns` (252 when it has none).
    """
    if len(returns) < 2:
        return math.nan
    if periods_per_year is None:
        periods_per_year = infer_periods_per_year(returns.index)
    return float(returns.std(ddof=1) * math.sqrt(periods_per_year))


def sharpe_ratio(returns: pd.Series, periods_per_year: float | None = None) -> float:
    """Annualised mean return over annualised volatility, with a zero risk-free rate.

    The risk-free rate is left at zero so the number needs no outside data; it
    therefore flatters the result whenever cash yields something.
    `periods_per_year` defaults as in `annualised_volatility`.
    """
    if periods_per_year is None:
        periods_per_year = infer_periods_per_year(returns.index)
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
    periods_per_year = infer_periods_per_year(values.index)
    return {
        "total_return": total_return(values),
        "cagr": cagr(values),
        "annualised_volatility": annualised_volatility(returns, periods_per_year),
        "sharpe": sharpe_ratio(returns, periods_per_year),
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


def regression_summary(
    portfolio_returns: pd.Series,
    benchmark_returns: pd.Series,
    periods_per_year: float | None = None,
) -> dict[str, float]:
    """Risk-adjusted comparison from regressing portfolio returns on benchmark returns.

    Ordinary least squares of `portfolio = alpha + beta * benchmark` on periodic
    returns, risk-free rate zero:
      * beta: covariance with the benchmark over the benchmark's variance.
      * alpha_annualised: the per-period intercept times the periods in a year
        (simple scaling, not compounded).
      * tracking_error: annualised sample standard deviation of the active
        return, portfolio minus benchmark.
      * information_ratio: annualised mean active return over tracking error.
    A value that cannot be computed (fewer than two returns, a benchmark that
    never moves, no tracking error) is NaN. No standard error is reported for
    alpha or beta, so neither should be read as statistically significant.
    """
    if not portfolio_returns.index.equals(benchmark_returns.index):
        raise ValueError("portfolio and benchmark returns must cover the same dates")
    names = ("beta", "alpha_annualised", "tracking_error", "information_ratio")
    if len(portfolio_returns) < 2:
        return dict.fromkeys(names, math.nan)
    if periods_per_year is None:
        periods_per_year = infer_periods_per_year(portfolio_returns.index)

    benchmark_variance = float(benchmark_returns.var(ddof=1))
    if benchmark_variance > 0:
        beta = float(portfolio_returns.cov(benchmark_returns, ddof=1)) / benchmark_variance
        intercept = float(portfolio_returns.mean()) - beta * float(benchmark_returns.mean())
        alpha = intercept * periods_per_year
    else:
        beta = alpha = math.nan

    active = portfolio_returns - benchmark_returns
    tracking_error = float(active.std(ddof=1)) * math.sqrt(periods_per_year)
    # A gap that is constant to rounding error has no meaningful ratio.
    scale = max(float(portfolio_returns.abs().max()), float(benchmark_returns.abs().max()))
    if tracking_error <= 1e-12 * scale * math.sqrt(periods_per_year):
        information_ratio = math.nan
    else:
        information_ratio = float(active.mean()) * periods_per_year / tracking_error
    return {
        "beta": beta,
        "alpha_annualised": alpha,
        "tracking_error": tracking_error,
        "information_ratio": information_ratio,
    }


def relative_summary(portfolio: pd.Series, benchmark: pd.Series) -> dict[str, float]:
    """`regression_summary` of the period returns of two value series on the same dates."""
    if not portfolio.index.equals(benchmark.index):
        raise ValueError("portfolio and benchmark must cover the same dates")
    periods_per_year = infer_periods_per_year(portfolio.index)
    return regression_summary(
        portfolio.pct_change().iloc[1:], benchmark.pct_change().iloc[1:], periods_per_year
    )
