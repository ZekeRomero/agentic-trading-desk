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

# Optional columns, kept when a source supplies them:
#   delist_return      return from the last close to the delisting proceeds,
#                      given only on a stock's final bar; the delisting date is
#                      that bar's date and the return is booked on the next row.
#   unadjusted_close   the price as printed that day, for the universe screen;
#   unadjusted_volume  shares as printed that day. These two come together.
OPTIONAL_COLUMNS: tuple[str, ...] = ("delist_return", "unadjusted_close", "unadjusted_volume")
UNADJUSTED_COLUMNS: tuple[str, str] = ("unadjusted_close", "unadjusted_volume")


class PriceSource(Protocol):
    """A provider of daily bars.

    `close` must already be adjusted for splits and dividends: factors and
    backtests treat close-to-close changes as total returns. A source may add
    any of `OPTIONAL_COLUMNS`.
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
    delist_return: pd.DataFrame | None = None
    unadjusted_close: pd.DataFrame | None = None
    unadjusted_volume: pd.DataFrame | None = None

    def without(self, ticker: str) -> PricePanel:
        """Drop one ticker, e.g. the benchmark, so it can never be selected as a holding."""
        return self.drop_tickers([ticker])

    def drop_tickers(self, tickers: list[str]) -> PricePanel:
        """The same panel without `tickers`, in every table it carries."""

        def drop(table: pd.DataFrame | None) -> pd.DataFrame | None:
            return None if table is None else table.drop(columns=tickers)

        return PricePanel(
            close=drop(self.close),
            volume=drop(self.volume),
            delist_return=drop(self.delist_return),
            unadjusted_close=drop(self.unadjusted_close),
            unadjusted_volume=drop(self.unadjusted_volume),
        )


def validate_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """Check and normalise vendor output so bad data fails at the boundary, not mid-backtest.

    Every close and volume must be a finite number (no NaN, no infinity), closes
    must be positive and volumes non-negative. A day a stock did not trade is
    expressed by leaving its row out, not by a blank value.

    Optional columns are kept when present. `delist_return` may be blank; where
    it is not, it must be a finite return of at least -100% on the ticker's
    last bar. `unadjusted_close` and `unadjusted_volume` must come together and
    follow the same rules as `close` and `volume`.
    """
    missing = [column for column in BAR_COLUMNS if column not in bars.columns]
    if missing:
        raise ValueError(f"bars are missing columns: {missing}")
    present = [column for column in OPTIONAL_COLUMNS if column in bars.columns]
    clean = bars.loc[:, [*BAR_COLUMNS, *present]].copy()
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
    clean = clean.sort_values(["date", "ticker"]).reset_index(drop=True)
    if "delist_return" in clean.columns:
        _check_delist_return(clean)
    _check_unadjusted(clean)
    return clean


def _check_delist_return(clean: pd.DataFrame) -> None:
    """A delisting return is a possible return, and only on the stock's final bar."""
    clean["delist_return"] = pd.to_numeric(clean["delist_return"]).astype(float)
    given = clean["delist_return"].notna()
    values = clean.loc[given, "delist_return"]
    if not np.isfinite(values).all() or (values < -1.0).any():
        raise ValueError("delist_return must be a finite return of at least -1 (-100%)")
    last_date = clean.groupby("ticker")["date"].transform("max")
    if (given & (clean["date"] != last_date)).any():
        raise ValueError("delist_return may only be given on a ticker's last bar")


def _check_unadjusted(clean: pd.DataFrame) -> None:
    """Unadjusted close and volume arrive as a pair and obey the same rules as the adjusted ones."""
    present = [column for column in UNADJUSTED_COLUMNS if column in clean.columns]
    if not present:
        return
    if len(present) != len(UNADJUSTED_COLUMNS):
        raise ValueError("unadjusted_close and unadjusted_volume must be supplied together")
    for column in UNADJUSTED_COLUMNS:
        clean[column] = pd.to_numeric(clean[column]).astype(float)
        if not np.isfinite(clean[column]).all():
            raise ValueError(f"bars contain an {column} that is not a finite number")
    if (clean["unadjusted_close"] <= 0).any():
        raise ValueError("bars contain an unadjusted_close that is zero or negative")
    if (clean["unadjusted_volume"] < 0).any():
        raise ValueError("bars contain a negative unadjusted_volume")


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

    def wide(column: str) -> pd.DataFrame | None:
        if column not in clean.columns:
            return None
        return clean.pivot(index="date", columns="ticker", values=column).sort_index()

    return PricePanel(
        close=wide("close"),
        volume=wide("volume"),
        delist_return=wide("delist_return"),
        unadjusted_close=wide("unadjusted_close"),
        unadjusted_volume=wide("unadjusted_volume"),
    )
