"""Price-only factors.

Every function maps a date-by-ticker table of adjusted closes to a table of the
same shape in which the row for date t uses closes up to t and nothing later.
Higher always means "more attractive" so factors can be combined without
tracking signs.
"""

from __future__ import annotations

import math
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


def low_volatility(
    close: pd.DataFrame, window: int = 126, min_coverage: float = 0.9
) -> pd.DataFrame:
    """Negative annualised volatility of daily returns, so calmer stocks score higher.

    The value on date t uses the `window` daily returns ending on t and needs
    two things, both judged from data up to t only:
      * history: the stock already had a price `window` rows before t, so a
        newly listed name gets no value until a full window has passed;
      * coverage: at least `min_coverage` of those returns exist. One missing
        bar removes two returns, so with the defaults up to six scattered
        missing bars are tolerated instead of blanking the stock for six months.
    The move across a missing bar is not in any daily return, so a jump hidden
    inside a gap is left out of the volatility.
    """
    if window < 2:
        raise ValueError("window must be at least 2")
    if not 0 < min_coverage <= 1:
        raise ValueError("min_coverage must be above 0 and at most 1")
    min_periods = max(2, math.ceil(window * min_coverage))
    volatility = daily_returns(close).rolling(window, min_periods=min_periods).std()
    listed_for_a_window = close.notna().cummax().shift(window, fill_value=False)
    return -volatility.where(listed_for_a_window) * np.sqrt(TRADING_DAYS_PER_YEAR)


FACTORS: dict[str, Factor] = {
    "momentum_12_1": momentum_12_1,
    "low_volatility": low_volatility,
}
