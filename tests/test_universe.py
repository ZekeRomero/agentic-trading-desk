"""The price and volume floor, and proof that it only looks backwards."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pipeline.factors.cross_section import apply_universe
from pipeline.universe import UniverseRules, eligible_mask, load_universe_rules
from tests.conftest import frame, shock_after

REPO_CONFIG = Path(__file__).resolve().parents[1] / "config" / "universe.yaml"


def test_repo_config_loads() -> None:
    rules = load_universe_rules(REPO_CONFIG)
    assert rules.min_price > 0
    assert rules.min_median_dollar_volume > 0
    assert rules.liquidity_window_days >= 1


def test_unknown_key_is_rejected(tmp_path) -> None:
    path = tmp_path / "universe.yaml"
    path.write_text("min_price: 5\nmin_median_dollar_volume: 1\nliquidity_window_days: 2\nx: 1\n")
    with pytest.raises(ValueError, match="missing or unknown keys"):
        load_universe_rules(path)


def test_missing_key_is_rejected(tmp_path) -> None:
    path = tmp_path / "universe.yaml"
    path.write_text("min_price: 5\n")
    with pytest.raises(ValueError, match="missing or unknown keys"):
        load_universe_rules(path)


def test_negative_floor_is_rejected() -> None:
    with pytest.raises(ValueError, match="cannot be negative"):
        UniverseRules(min_price=-1, min_median_dollar_volume=0, liquidity_window_days=1)


def test_price_floor_excludes_cheap_stock() -> None:
    close = frame({"CHEAP": [4.99, 4.99, 4.99], "OK": [5.0, 5.0, 5.0]})
    volume = frame({"CHEAP": [1e6] * 3, "OK": [1e6] * 3})
    mask = eligible_mask(close, volume, UniverseRules(5.0, 0.0, 1))
    assert not mask["CHEAP"].any()
    assert mask["OK"].all()


def test_volume_floor_uses_median_dollar_volume() -> None:
    close = frame({"A": [10.0, 10.0, 10.0]})
    volume = frame({"A": [100.0, 1.0, 100.0]})
    passing = eligible_mask(close, volume, UniverseRules(1.0, 1000.0, 3))
    failing = eligible_mask(close, volume, UniverseRules(1.0, 1000.01, 3))
    assert passing["A"].iloc[-1]
    assert not failing["A"].iloc[-1]


def test_one_volume_spike_does_not_make_a_thin_stock_eligible() -> None:
    close = frame({"A": [10.0, 10.0, 10.0]})
    volume = frame({"A": [1.0, 1e9, 1.0]})
    mask = eligible_mask(close, volume, UniverseRules(1.0, 1000.0, 3))
    assert not mask["A"].iloc[-1]


def test_incomplete_liquidity_window_is_not_eligible() -> None:
    close = frame({"A": [10.0] * 4})
    volume = frame({"A": [1e6] * 4})
    mask = eligible_mask(close, volume, UniverseRules(1.0, 1.0, 3))
    assert list(mask["A"]) == [False, False, True, True]


def test_missing_price_is_not_eligible() -> None:
    close = frame({"A": [10.0, np.nan, 10.0]})
    volume = frame({"A": [1e6] * 3})
    mask = eligible_mask(close, volume, UniverseRules(1.0, 1.0, 1))
    assert list(mask["A"]) == [True, False, True]


def test_mask_ignores_future_data(stocks, rules) -> None:
    cut = 200
    shocked_close = shock_after(stocks.close, cut, seed=1)
    shocked_volume = shock_after(stocks.volume, cut, seed=2)
    before = eligible_mask(stocks.close, stocks.volume, rules)
    after = eligible_mask(shocked_close, shocked_volume, rules)
    pd.testing.assert_frame_equal(before.iloc[: cut + 1], after.iloc[: cut + 1])


def test_synthetic_universe_has_both_eligible_and_excluded_names(stocks, rules) -> None:
    last = eligible_mask(stocks.close, stocks.volume, rules).iloc[-1]
    assert 0 < last.sum() < len(last)


def test_apply_universe_blanks_ineligible_values() -> None:
    raw = frame({"A": [1.0, 2.0], "B": [3.0, 4.0]})
    eligible = frame({"A": [1, 0], "B": [1, 1]}).astype(bool)
    screened = apply_universe(raw, eligible)
    assert np.isnan(screened.loc[screened.index[1], "A"])
    assert screened.loc[screened.index[1], "B"] == 4.0
