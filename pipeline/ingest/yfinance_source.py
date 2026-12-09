"""yfinance adapter, the plan's prototyping price source.

UNTESTED AGAINST THE LIVE API. Only the reshaping of a download-style table is
covered by tests; the network call has never been run from this repository.
yfinance is unofficial, breaks without notice, and lists only currently traded
names, so any backtest on it carries survivorship bias.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import pandas as pd

from pipeline.ingest.base import clip_dates, validate_bars

Downloader = Callable[..., pd.DataFrame]


def _default_downloader() -> Downloader:
    """Import lazily so the rest of the pipeline works without the optional extra."""
    try:
        import yfinance
    except ImportError as error:
        raise RuntimeError(
            "yfinance is not installed; run `uv sync --extra yfinance` to use this adapter"
        ) from error
    return yfinance.download


def _long(table: pd.DataFrame, value_name: str) -> pd.DataFrame:
    """One (date, ticker, value) row per cell of a date-by-ticker table."""
    named = table.rename_axis(index="date", columns="ticker").reset_index()
    return named.melt(id_vars="date", value_name=value_name)


def normalise_download(raw: pd.DataFrame) -> pd.DataFrame:
    """Turn a (field, ticker) column table into canonical bars.

    Days where a ticker has no close are dropped rather than filled, so a gap
    stays visible downstream.
    """
    if not isinstance(raw.columns, pd.MultiIndex):
        raise ValueError("expected columns indexed by (field, ticker)")
    bars = _long(raw["Close"], "close").merge(_long(raw["Volume"], "volume"), on=["date", "ticker"])
    return validate_bars(bars.dropna(subset=["close"]).fillna({"volume": 0.0}))


class YFinancePriceSource:
    """Adjusted daily bars for an explicit ticker list."""

    name = "yfinance"
    is_synthetic = False

    def __init__(self, tickers: Sequence[str], downloader: Downloader | None = None) -> None:
        if not tickers:
            raise ValueError("at least one ticker is required")
        self._tickers = list(tickers)
        self._downloader = downloader

    def daily_bars(self, start: date | None = None, end: date | None = None) -> pd.DataFrame:
        """Download with adjusted closes, then reshape and window."""
        download = self._downloader or _default_downloader()
        options: dict[str, Any] = {
            "tickers": self._tickers,
            "start": start,
            "auto_adjust": True,
            "group_by": "column",
            "progress": False,
        }
        return clip_dates(normalise_download(download(**options)), start, end)
