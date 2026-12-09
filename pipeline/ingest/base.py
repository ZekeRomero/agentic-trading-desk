"""The one interface every price vendor sits behind.

Downstream code only ever sees the canonical long table defined here, so
swapping a vendor means writing one adapter and touching nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

import numpy as np
import pandas as pd

BAR_COLUMNS: tuple[str, ...] = ("date", "ticker", "close", "volume")


class PriceSource(Protocol):
    """A provider of daily bars.

    `close` must already be adjusted for splits and dividends: factors and
    backtests treat close-to-close changes as total returns.
    """

    name: str
    is_synthetic: bool

    def daily_bars(self, start: date | None = None, end: date | None = None) -> pd.DataFrame:
        """Return bars with exactly `BAR_COLUMNS`, between `start` and `end` inclusive."""
        ...


@dataclass(frozen=True)
class PricePanel:
    """Bars pivoted to date-by-ticker tables, the shape the maths wants."""

    close: pd.DataFrame
    volume: pd.DataFrame

    def without(self, ticker: str) -> PricePanel:
        """Drop one ticker, e.g. the benchmark, so it can never be selected as a holding."""
        return PricePanel(
            close=self.close.drop(columns=ticker), volume=self.volume.drop(columns=ticker)
        )


def validate_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """Check and normalise vendor output so bad data fails at the boundary, not mid-backtest.

    Every close and volume must be a finite number (no NaN, no infinity), closes
    must be positive and volumes non-negative. A day a stock did not trade is
    expressed by leaving its row out, not by a blank value.
    """
    missing = [column for column in BAR_COLUMNS if column not in bars.columns]
    if missing:
        raise ValueError(f"bars are missing columns: {missing}")
    clean = bars.loc[:, list(BAR_COLUMNS)].copy()
    clean["date"] = pd.to_datetime(clean["date"]).dt.normalize()
    clean["ticker"] = clean["ticker"].astype(str)
    clean["close"] = pd.to_numeric(clean["close"]).astype(float)
    clean["volume"] = pd.to_numeric(clean["volume"]).astype(float)
    if clean.duplicated(subset=["date", "ticker"]).any():
        raise ValueError("bars contain more than one row for the same date and ticker")
    if not np.isfinite(clean["close"]).all():
        raise ValueError("bars contain a close that is not a finite number")
    if not np.isfinite(clean["volume"]).all():
        raise ValueError("bars contain a volume that is not a finite number")
    if (clean["close"] <= 0).any():
        raise ValueError("bars contain a close that is zero or negative")
    if (clean["volume"] < 0).any():
        raise ValueError("bars contain a negative volume")
    return clean.sort_values(["date", "ticker"]).reset_index(drop=True)


def clip_dates(bars: pd.DataFrame, start: date | None, end: date | None) -> pd.DataFrame:
    """Keep rows inside the requested window; shared so every adapter treats bounds alike."""
    keep = pd.Series(True, index=bars.index)
    if start is not None:
        keep &= bars["date"] >= pd.Timestamp(start)
    if end is not None:
        keep &= bars["date"] <= pd.Timestamp(end)
    return bars.loc[keep].reset_index(drop=True)


def to_panel(bars: pd.DataFrame) -> PricePanel:
    """Pivot validated bars to wide tables; a missing bar stays NaN rather than being filled."""
    clean = validate_bars(bars)
    close = clean.pivot(index="date", columns="ticker", values="close").sort_index()
    volume = clean.pivot(index="date", columns="ticker", values="volume").sort_index()
    return PricePanel(close=close, volume=volume)
