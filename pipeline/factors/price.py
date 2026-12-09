"""Price-only factors.

Every function maps a date-by-ticker table of adjusted closes to a table of the
same shape in which the row for date t uses closes up to t and nothing later.
Higher always means "more attractive" so factors can be combined without
tracking signs.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252

Factor = Callable[[pd.DataFrame], pd.DataFrame]


def daily_returns(close: pd.DataFrame) -> pd.DataFrame:
    """Close-to-close simple returns; a gap in prices stays a gap instead of being bridged."""
    return close.pct_change(fill_method=None)


def momentum_12_1(close: pd.DataFrame, lookback: int = 252, skip: int = 21) -> pd.DataFrame:
    """Return over the past `lookback` days, leaving out the latest `skip` days.

    The latest month is skipped because very recent returns tend to reverse,
    which would blur the longer trend this factor is meant to capture.
    """
    if not 0 <= skip < lookback:
        raise ValueError("skip must be at least 0 and smaller than lookback")
    return close.shift(skip) / close.shift(lookback) - 1.0


def low_volatility(close: pd.DataFrame, window: int = 126) -> pd.DataFrame:
    """Negative annualised volatility of daily returns, so calmer stocks score higher."""
    if window < 2:
        raise ValueError("window must be at least 2")
    volatility = daily_returns(close).rolling(window, min_periods=window).std()
    return -volatility * np.sqrt(TRADING_DAYS_PER_YEAR)


FACTORS: dict[str, Factor] = {
    "momentum_12_1": momentum_12_1,
    "low_volatility": low_volatility,
}
