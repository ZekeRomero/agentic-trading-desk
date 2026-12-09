"""Shared fixtures. All price data here is synthetic or typed in by hand."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from pipeline.ingest import SYNTHETIC_BENCHMARK, PricePanel, SyntheticPriceSource, to_panel
from pipeline.universe import UniverseRules


@pytest.fixture(scope="session")
def source() -> SyntheticPriceSource:
    return SyntheticPriceSource(seed=11, n_tickers=40, n_days=420)


@pytest.fixture(scope="session")
def stocks(source: SyntheticPriceSource) -> PricePanel:
    return to_panel(source.daily_bars()).without(SYNTHETIC_BENCHMARK)


@pytest.fixture
def rules() -> UniverseRules:
    return UniverseRules(min_price=5.0, min_median_dollar_volume=1e6, liquidity_window_days=20)


def frame(columns: dict[str, list[float]]) -> pd.DataFrame:
    """A date-by-ticker table from literal columns, on consecutive business days."""
    length = len(next(iter(columns.values())))
    return pd.DataFrame(columns, index=pd.bdate_range("2020-01-01", periods=length), dtype=float)


def shock_after(table: pd.DataFrame, position: int, seed: int = 0) -> pd.DataFrame:
    """Copy of `table` with every row after `position` multiplied by random noise."""
    rng = np.random.default_rng(seed)
    shocked = table.copy()
    tail = shocked.iloc[position + 1 :]
    shocked.iloc[position + 1 :] = tail * rng.uniform(0.5, 2.0, size=tail.shape)
    return shocked
