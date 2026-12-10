"""SYNTHETIC price generator for tests and the demo run.

These are random numbers, not market data. Returns follow a one-factor model
with no predictable component, so any factor "edge" measured on them is noise.
Results on this data say the code runs; they say nothing about markets.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from pipeline.ingest.base import clip_dates, validate_bars

SYNTHETIC_BENCHMARK = "SYNMKT"


@dataclass(frozen=True)
class SyntheticPriceSource:
    """Seeded, deterministic fake bars: the same arguments always give the same table.

    Tickers are named SYN000, SYN001, ... so they cannot be mistaken for real
    symbols. Starting prices and volumes are spread widely on purpose, so some
    names fall under the universe floors and the screen has work to do.

    A seeded share of names (`delist_fraction`, rounded down) delists at a
    random date in the second half of the history, with a delisting return
    drawn uniformly from `delist_return_range`. Those draws use their own
    random stream, so every price of every other name, and of a delisted name
    before its exit, is identical to a run with no delistings.
    """

    seed: int = 7
    n_tickers: int = 200
    n_days: int = 1260
    first_date: str = "2015-01-02"
    delist_fraction: float = 0.1
    delist_return_range: tuple[float, float] = (-0.8, 0.1)
    name: str = "synthetic"
    is_synthetic: bool = True

    def daily_bars(self, start: date | None = None, end: date | None = None) -> pd.DataFrame:
        """Generate the full history, then window it, so windows never change the values."""
        rng = np.random.default_rng(self.seed)
        dates = pd.bdate_range(self.first_date, periods=self.n_days)
        market = rng.normal(0.0003, 0.01, size=self.n_days)
        beta = rng.uniform(0.5, 1.5, size=self.n_tickers)
        idio_vol = rng.uniform(0.01, 0.03, size=self.n_tickers)
        noise = rng.normal(0.0, 1.0, size=(self.n_days, self.n_tickers))
        returns = np.clip(market[:, None] * beta + noise * idio_vol, -0.5, None)
        first_price = np.exp(rng.uniform(np.log(2.0), np.log(200.0), size=self.n_tickers))
        close = first_price * np.cumprod(1.0 + returns, axis=0)
        base_volume = np.exp(rng.uniform(np.log(1e4), np.log(5e6), size=self.n_tickers))
        volume = np.round(base_volume * rng.lognormal(0.0, 0.3, size=close.shape))

        tickers = [f"SYN{i:03d}" for i in range(self.n_tickers)]
        stocks = pd.DataFrame(
            {
                "date": np.repeat(dates, self.n_tickers),
                "ticker": np.tile(tickers, self.n_days),
                "close": close.ravel(),
                "volume": volume.ravel(),
                "delist_return": np.nan,
            }
        )
        stocks = self._delist(stocks, dates, tickers)
        benchmark = pd.DataFrame(
            {
                "date": dates,
                "ticker": SYNTHETIC_BENCHMARK,
                "close": 100.0 * np.cumprod(1.0 + market),
                "volume": 1e8,
                "delist_return": np.nan,
            }
        )
        bars = validate_bars(pd.concat([stocks, benchmark], ignore_index=True))
        return clip_dates(bars, start, end)

    def _delist(
        self, stocks: pd.DataFrame, dates: pd.DatetimeIndex, tickers: list[str]
    ) -> pd.DataFrame:
        """Cut the chosen names' history after their last bar; put the return on that bar."""
        if not 0.0 <= self.delist_fraction <= 1.0:
            raise ValueError("delist_fraction must be between 0 and 1")
        count = int(self.n_tickers * self.delist_fraction)
        if count == 0:
            return stocks
        rng = np.random.default_rng([self.seed, 1])
        chosen = rng.choice(self.n_tickers, size=count, replace=False)
        last_rows = rng.integers(self.n_days // 2, self.n_days - 1, size=count)
        low, high = self.delist_return_range
        returns = rng.uniform(low, high, size=count)
        keep = pd.Series(True, index=stocks.index)
        for index, last_row, value in zip(chosen, last_rows, returns, strict=True):
            ticker = stocks["ticker"] == tickers[index]
            keep &= ~(ticker & (stocks["date"] > dates[last_row]))
            stocks.loc[ticker & (stocks["date"] == dates[last_row]), "delist_return"] = value
        return stocks.loc[keep]
