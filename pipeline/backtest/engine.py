"""Daily, vectorised, close-to-close backtest of a long-only, equal-weight, top-N portfolio.

There is no order book and no event queue: every day the holdings earn that
day's close-to-close return, and on a rebalance date the weights are reset at
that close. At each rebalance the simulation sees only the scores of the signal
date, and it trades `trade_lag` days later, so a decision can never use a price
from its own future. There is no shorting and no leverage: weights are
non-negative and sum to at most 1, with the rest in cash earning nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from pipeline.backtest.metrics import years_spanned
from pipeline.delisting import delisting_exits, with_delisting_proceeds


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

    `values` starts at 1.0, the whole stake in cash, at the last close before
    the first trade date; the next row is the first trade date, net of that
    day's costs. Every return measured from the first value therefore includes
    the cost of getting invested. `weights`, `turnover`, and `costs` have one
    row per rebalance, indexed by trade date. `turnover` is two-sided: the sum
    of the absolute weight changes, buys plus sells, so the initial build from
    cash counts as 1.0 and a full switch from one name to another as 2.0.
    """

    values: pd.Series
    weights: pd.DataFrame
    signal_dates: pd.Series
    turnover: pd.Series
    costs: pd.Series

    @property
    def first_trade_date(self) -> pd.Timestamp:
        """Date of the first rebalance, one row after the start of `values`."""
        return self.turnover.index[0]

    def annual_turnover_one_way(self) -> float:
        """Share of the portfolio replaced per year, leaving out the initial build.

        Half of the two-sided turnover of every rebalance after the first: a
        full switch from one name to another counts as 1.0, not 2.0. This is
        the conventional turnover figure. Halving is exact while the portfolio
        stays fully invested; when cash is being put to work or raised, buys and
        sells differ and this is their average.
        """
        years = years_spanned(self.values)
        if years <= 0:
            return float("nan")
        return float(0.5 * self.turnover.iloc[1:].sum() / years)

    def annual_turnover_two_sided(self) -> float:
        """Dollars bought plus dollars sold per year, as a multiple of portfolio value.

        Includes the initial build from cash. This is the quantity costs are
        charged on, so it is the one to multiply by `cost_bps`.
        """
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
    close: pd.DataFrame,
    scores: pd.DataFrame,
    config: BacktestConfig,
    delist_return: pd.DataFrame | None = None,
) -> BacktestResult:
    """Simulate the portfolio from the close before the first trade to the end of the data.

    The value series opens at 1.0 in cash on the last date before the first
    trade. Between rebalances weights drift with prices. On a trade date the
    day's return is earned on the old holdings first, then the portfolio moves
    to the new targets and pays `cost_bps` on the absolute change in each
    weight.

    Missing prices. Each holding is valued at its last valid close, so a day
    without a price earns nothing and the whole move across the gap, loss or
    gain, is booked on the day the price comes back. Only prices up to the
    current day are used. Three consequences are approximations, not facts:
      * a trade on a day without a price is booked at the last valid close,
        which may be stale;
      * a name whose price never comes back and has no `delist_return` is
        carried at its last valid close for the rest of the run, or until a
        rebalance drops it, and is then sold at that stale price, so the loss a
        real delisting usually brings is missing and the result is too high;
      * a name bought before it has ever had a price earns nothing until its
        first close, and is valued from that close onwards.

    Delistings. When `delist_return` is given, a name with a delisting return
    on its last bar earns that return on the next row and its weight then
    moves to cash, free of cost. A name that has already exited is never
    bought again, even if a score for it is supplied.
    """
    if not close.index.equals(scores.index) or not close.columns.equals(scores.columns):
        raise ValueError("close and scores must share the same dates and tickers")
    schedule = rebalance_schedule(scores, config.rebalance_every, config.trade_lag)
    if not schedule:
        raise ValueError("no date has a score, so there is nothing to backtest")

    signal_for_trade = {trade: signal for signal, trade in schedule}
    first_trade = schedule[0][1]
    # trade_lag >= 1, so there is always a row before the first trade date.
    start = close.index[close.index.get_loc(first_trade) - 1]
    days = close.index[close.index >= first_trade]
    # Forward-filling looks backwards only: the return on the day a price comes
    # back is measured from the last valid close before the gap.
    exits: dict[str, pd.Timestamp] = {}
    priced = close
    if delist_return is not None:
        delist_return = delist_return.reindex_like(close)
        exits = delisting_exits(close, delist_return)
        priced = with_delisting_proceeds(close, delist_return)
    exiting_on: dict[pd.Timestamp, list[str]] = {}
    for ticker, exit_day in exits.items():
        exiting_on.setdefault(exit_day, []).append(ticker)
    last_valid_close = priced.ffill()
    returns = last_valid_close.pct_change(fill_method=None).fillna(0.0)
    cost_rate = config.cost_bps / 10_000.0

    weights = pd.Series(0.0, index=close.columns)
    value = 1.0
    values: dict[pd.Timestamp, float] = {start: value}
    held: dict[pd.Timestamp, pd.Series] = {}
    turnover: dict[pd.Timestamp, float] = {}
    costs: dict[pd.Timestamp, float] = {}

    for day in days:
        growth = 1.0 + float((weights * returns.loc[day]).sum())
        weights = weights * (1.0 + returns.loc[day]) / growth
        value *= growth
        if day in exiting_on:
            weights.loc[exiting_on[day]] = 0.0
        if day in signal_for_trade:
            target = target_weights(scores.loc[signal_for_trade[day]], config.top_n)
            gone = [ticker for ticker, exit_day in exits.items() if exit_day <= day]
            target.loc[gone] = 0.0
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

    The portfolio's first value is 1.0 in cash at the close before its first
    trade, and the benchmark is rebased to exactly 1.0 on that same date, so
    both start from the same money before any cost is paid. The benchmark is
    invested from that close and pays no costs; the portfolio is invested one
    day later.
    """
    aligned = benchmark_close.reindex(portfolio_values.index)
    if aligned.isna().any():
        raise ValueError("benchmark is missing prices on dates the portfolio covers")
    return (aligned / aligned.iloc[0]).rename("benchmark")
