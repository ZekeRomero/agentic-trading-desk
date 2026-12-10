"""Delisting returns: what a holder received when a stock stopped trading.

A source that supplies `delist_return` gives it on the stock's final bar: the
return from that last close to the value the holder ended up with (cash in a
merger, or what was left after a forced delisting). It is booked on the next
row of the date index, and from then on the position is cash. Without this,
a stock that stops trading is either silently dropped from evaluation or
carried at its last price in a backtest; both overstate results, because
delistings for poor performance usually come with a further loss.

A delisting on the very last row of the data has no later row to be booked
on and is ignored: the stock simply has no more history in the window.
"""

from __future__ import annotations

import pandas as pd


def _last_bar_returns(delist_return: pd.DataFrame) -> dict[tuple[pd.Timestamp, str], float]:
    """(date, ticker) -> delisting return, for every delisting supplied."""
    found: dict[tuple[pd.Timestamp, str], float] = {}
    for ticker in delist_return.columns:
        column = delist_return[ticker].dropna()
        for last_date, value in column.items():
            found[(last_date, str(ticker))] = float(value)
    return found


def delisting_exits(close: pd.DataFrame, delist_return: pd.DataFrame) -> dict[str, pd.Timestamp]:
    """Ticker -> the date the delisting return is booked: the row after its last bar."""
    exits: dict[str, pd.Timestamp] = {}
    for (last_date, ticker), _ in _last_bar_returns(delist_return).items():
        position = close.index.get_loc(last_date)
        if position + 1 < len(close.index):
            exits[str(ticker)] = close.index[position + 1]
    return exits


def with_delisting_proceeds(close: pd.DataFrame, delist_return: pd.DataFrame) -> pd.DataFrame:
    """Closes with every row after a delisting set to last close x (1 + delisting return).

    The flat price after the exit behaves like cash: the move into it is the
    delisting return, and nothing moves after it. Rows up to and including the
    last bar are untouched, so nothing earlier can see the delisting.
    """
    extended = close.copy()
    for (last_date, ticker), value in _last_bar_returns(delist_return).items():
        position = close.index.get_loc(last_date)
        last_close = close[ticker].iloc[position]
        extended.iloc[position + 1 :, extended.columns.get_loc(ticker)] = last_close * (1.0 + value)
    return extended
