"""Walk-forward backtest of a long-only, equal-weight, top-N portfolio.

The simulation steps through time one day at a time. At each rebalance it sees
only the scores of the signal date, and it trades `trade_lag` days later, so a
decision can never use a price from its own future. There is no shorting and no
leverage: weights are non-negative and sum to at most 1, with the rest in cash
earning nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from pipeline.backtest.metrics import years_spanned


@dataclass(frozen=True)
class BacktestConfig:
    """Portfolio rules. `cost_bps` is charged on every dollar bought or sold."""

    top_n: int = 10
    rebalance_every: int = 21
    trade_lag: int = 1
    cost_bps: float = 10.0

    def __post_init__(self) -> None:
        if self.top_n < 1 or self.rebalance_every < 1:
            raise ValueError("top_n and rebalance_every must be at least 1")
        if self.trade_lag < 1:
            raise ValueError("trade_lag must be at least 1: a signal cannot trade at its own close")
        if self.cost_bps < 0:
            raise ValueError("cost_bps cannot be negative")


@dataclass(frozen=True)
class BacktestResult:
    """Daily value plus the audit trail of what was held and what trading cost.

    `values` starts at the first trade date, already net of that day's costs,
    from a starting stake of 1.0. `weights`, `turnover`, and `costs` have one
    row per rebalance, indexed by trade date.
    """

    values: pd.Series
    weights: pd.DataFrame
    signal_dates: pd.Series
    turnover: pd.Series
    costs: pd.Series

    def annual_turnover(self) -> float:
        """Dollars traded per year as a multiple of portfolio value (buys plus sells)."""
        years = years_spanned(self.values)
        return float(self.turnover.sum() / years) if years > 0 else float("nan")


def target_weights(scores: pd.Series, top_n: int) -> pd.Series:
    """Give 1/top_n to each of the best-scoring names; unscored names get nothing.

    When fewer than `top_n` names have a score the shortfall stays in cash
    instead of being piled into the names that remain. Ties break by ticker so
    the result is reproducible.
    """
    ranked = scores.dropna().sort_index().sort_values(ascending=False, kind="stable")
    weights = pd.Series(0.0, index=scores.index)
    weights.loc[ranked.index[:top_n]] = 1.0 / top_n
    return weights


def rebalance_schedule(
    scores: pd.DataFrame, rebalance_every: int, trade_lag: int
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Pairs of (signal date, trade date), starting at the first date with any score."""
    scored = np.flatnonzero(scores.notna().any(axis=1).to_numpy())
    if scored.size == 0:
        return []
    dates = scores.index
    starts = range(int(scored[0]), len(dates) - trade_lag, rebalance_every)
    return [(dates[position], dates[position + trade_lag]) for position in starts]


def run_backtest(
    close: pd.DataFrame, scores: pd.DataFrame, config: BacktestConfig
) -> BacktestResult:
    """Simulate the portfolio from the first trade date to the end of the data.

    Between rebalances weights drift with prices. On a trade date the day's
    return is earned on the old holdings first, then the portfolio moves to the
    new targets and pays `cost_bps` on the absolute change in each weight. A
    held name whose price goes missing is carried at its last price until the
    next rebalance drops it; that understates the damage of a real delisting.
    """
    if not close.index.equals(scores.index) or not close.columns.equals(scores.columns):
        raise ValueError("close and scores must share the same dates and tickers")
    schedule = rebalance_schedule(scores, config.rebalance_every, config.trade_lag)
    if not schedule:
        raise ValueError("no date has a score, so there is nothing to backtest")

    signal_for_trade = {trade: signal for signal, trade in schedule}
    first_trade = schedule[0][1]
    days = close.index[close.index >= first_trade]
    returns = close.pct_change(fill_method=None).fillna(0.0)
    cost_rate = config.cost_bps / 10_000.0

    weights = pd.Series(0.0, index=close.columns)
    value = 1.0
    values: dict[pd.Timestamp, float] = {}
    held: dict[pd.Timestamp, pd.Series] = {}
    turnover: dict[pd.Timestamp, float] = {}
    costs: dict[pd.Timestamp, float] = {}

    for day in days:
        growth = 1.0 + float((weights * returns.loc[day]).sum())
        weights = weights * (1.0 + returns.loc[day]) / growth
        value *= growth
        if day in signal_for_trade:
            target = target_weights(scores.loc[signal_for_trade[day]], config.top_n)
            traded = float((target - weights).abs().sum())
            costs[day] = value * cost_rate * traded
            value -= costs[day]
            turnover[day] = traded
            weights = target
            held[day] = target
        values[day] = value

    return BacktestResult(
        values=pd.Series(values, name="portfolio"),
        weights=pd.DataFrame(held).T,
        signal_dates=pd.Series(signal_for_trade, name="signal_date"),
        turnover=pd.Series(turnover, name="turnover"),
        costs=pd.Series(costs, name="cost"),
    )


def benchmark_values(benchmark_close: pd.Series, portfolio_values: pd.Series) -> pd.Series:
    """Buy-and-hold benchmark over the portfolio's dates, rebased to the same 1.0 stake.

    The portfolio's first value is one day's costs below 1.0, so the benchmark
    is rebased to exactly 1.0 on that date: both start from the same money.
    """
    aligned = benchmark_close.reindex(portfolio_values.index)
    if aligned.isna().any():
        raise ValueError("benchmark is missing prices on dates the portfolio covers")
    return (aligned / aligned.iloc[0]).rename("benchmark")
