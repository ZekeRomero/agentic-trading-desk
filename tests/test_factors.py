"""Factor formulas checked by hand, and proof that none of them reads the future."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from pipeline.factors.cross_section import (
    COMPOSITE,
    build_scores,
    composite,
    rank_pct,
    zscore,
)
from pipeline.factors.price import FACTORS, low_volatility, momentum_12_1
from pipeline.universe import eligible_mask
from tests.conftest import frame, shock_after


def test_momentum_matches_hand_calculation() -> None:
    close = frame({"A": [10.0, 11.0, 12.0, 15.0, 18.0, 30.0]})
    momentum = momentum_12_1(close, lookback=4, skip=1)
    # On the last day: close one day ago (18) over close four days ago (11).
    assert momentum["A"].iloc[-1] == pytest.approx(18.0 / 11.0 - 1.0)
    assert momentum["A"].iloc[:4].isna().all()


def test_momentum_skips_the_most_recent_days() -> None:
    close = frame({"A": [10.0, 11.0, 12.0, 15.0, 18.0, 30.0]})
    changed = close.copy()
    changed.iloc[-1] = 1.0
    original = momentum_12_1(close, lookback=4, skip=1).iloc[-1]
    assert momentum_12_1(changed, lookback=4, skip=1).iloc[-1].equals(original)


def test_momentum_rejects_skip_longer_than_lookback() -> None:
    with pytest.raises(ValueError, match="smaller than lookback"):
        momentum_12_1(frame({"A": [1.0, 2.0]}), lookback=5, skip=5)


def test_low_volatility_matches_hand_calculation() -> None:
    close = frame({"A": [100.0, 110.0, 99.0, 108.9]})
    # Daily returns are +10%, -10%, +10%.
    expected = -np.std([0.10, -0.10, 0.10], ddof=1) * np.sqrt(252)
    volatility = low_volatility(close, window=3)
    assert volatility["A"].iloc[-1] == pytest.approx(expected)
    assert volatility["A"].iloc[:3].isna().all()


def test_low_volatility_scores_calmer_stock_higher() -> None:
    close = frame({"CALM": [100.0, 101.0, 100.0, 101.0], "WILD": [100.0, 120.0, 90.0, 130.0]})
    last = low_volatility(close, window=3).iloc[-1]
    assert last["CALM"] > last["WILD"]


@pytest.mark.parametrize("name", sorted(FACTORS))
def test_factor_ignores_future_prices(name: str, stocks) -> None:
    cut = 300
    before = FACTORS[name](stocks.close)
    after = FACTORS[name](shock_after(stocks.close, cut))
    pd.testing.assert_frame_equal(before.iloc[: cut + 1], after.iloc[: cut + 1])
    assert not before.iloc[cut + 1 :].equals(after.iloc[cut + 1 :])


def test_zscore_has_zero_mean_and_unit_spread_per_date() -> None:
    values = frame({"A": [1.0, 5.0], "B": [2.0, 7.0], "C": [3.0, 9.0], "D": [6.0, 1.0]})
    scored = zscore(values)
    assert np.allclose(scored.mean(axis=1), 0.0)
    assert np.allclose(scored.std(axis=1, ddof=0), 1.0)


def test_zscore_caps_outliers() -> None:
    values = frame({f"T{i}": [0.0] for i in range(30)} | {"BIG": [1000.0]})
    assert zscore(values, clip=3.0)["BIG"].iloc[0] == 3.0


def test_zscore_of_constant_row_is_nan() -> None:
    assert zscore(frame({"A": [2.0], "B": [2.0]})).isna().all(axis=None)


def test_zscore_skips_missing_names() -> None:
    values = frame({"A": [1.0], "B": [3.0], "C": [np.nan]})
    scored = zscore(values).iloc[0]
    assert scored["A"] == pytest.approx(-1.0)
    assert scored["B"] == pytest.approx(1.0)
    assert np.isnan(scored["C"])


def test_rank_pct_orders_within_date() -> None:
    ranks = rank_pct(frame({"A": [3.0], "B": [1.0], "C": [2.0], "D": [np.nan]})).iloc[0]
    assert ranks["A"] == pytest.approx(1.0)
    assert ranks["B"] == pytest.approx(1 / 3)
    assert np.isnan(ranks["D"])


def test_composite_is_equal_weight_average() -> None:
    first = frame({"A": [1.0], "B": [-1.0]})
    second = frame({"A": [3.0], "B": [1.0]})
    combined = composite({"x": first, "y": second}).iloc[0]
    assert combined["A"] == pytest.approx(2.0)
    assert combined["B"] == pytest.approx(0.0)


def test_composite_needs_every_component() -> None:
    first = frame({"A": [1.0], "B": [np.nan]})
    second = frame({"A": [3.0], "B": [1.0]})
    assert np.isnan(composite({"x": first, "y": second})["B"].iloc[0])


def test_composite_rejects_empty_input() -> None:
    with pytest.raises(ValueError, match="at least one factor"):
        composite({})


def test_build_scores_never_scores_an_ineligible_name(stocks, rules) -> None:
    eligible = eligible_mask(stocks.close, stocks.volume, rules)
    scores = build_scores(stocks.close, eligible)
    assert set(scores) == set(FACTORS) | {COMPOSITE}
    for table in scores.values():
        assert table.where(~eligible).isna().all(axis=None)
    assert scores[COMPOSITE].notna().any(axis=None)


def test_scores_ignore_future_prices_and_volumes(stocks, rules) -> None:
    cut = 330
    close, volume = shock_after(stocks.close, cut, 5), shock_after(stocks.volume, cut, 6)
    before = build_scores(stocks.close, eligible_mask(stocks.close, stocks.volume, rules))
    after = build_scores(close, eligible_mask(close, volume, rules))
    for name in before:
        pd.testing.assert_frame_equal(before[name].iloc[: cut + 1], after[name].iloc[: cut + 1])


def _wiggly(length: int, seed: int = 0) -> list[float]:
    """A strictly positive price path with some movement on every day."""
    steps = np.random.default_rng(seed).normal(0.0, 0.01, length)
    return list(100.0 * np.exp(np.cumsum(steps)))


def test_one_missing_bar_does_not_blank_low_volatility_for_months() -> None:
    close = frame({"A": _wiggly(400)})
    gapped = close.copy()
    gapped.iloc[200] = np.nan
    volatility = low_volatility(gapped)["A"]
    # 126 returns need 127 prices, so the first value is on row 126; none is lost after that.
    assert volatility.iloc[:126].isna().all()
    assert volatility.iloc[126:].notna().all()


def test_missing_bar_changes_low_volatility_only_while_it_is_inside_the_window() -> None:
    close = frame({"A": _wiggly(400)})
    gapped = close.copy()
    gapped.iloc[200] = np.nan
    full, holed = low_volatility(close)["A"], low_volatility(gapped)["A"]
    # The missing bar removes returns 200 and 201, which sit in the windows ending 200..326.
    pd.testing.assert_series_equal(full.iloc[:200], holed.iloc[:200])
    pd.testing.assert_series_equal(full.iloc[327:], holed.iloc[327:])
    expected = np.std(close["A"].pct_change().iloc[202:251], ddof=1)
    window_of_49 = low_volatility(gapped, window=50)["A"].iloc[250]
    assert window_of_49 == pytest.approx(-expected * np.sqrt(252))


def test_low_volatility_stays_missing_when_too_many_bars_are_missing() -> None:
    close = frame({"A": _wiggly(400)})
    close.iloc[200:230] = np.nan
    volatility = low_volatility(close)["A"]
    # 30 missing bars leave fewer than 90% of a 126-day window until the hole has rolled out.
    assert volatility.iloc[215:300].isna().all()
    assert volatility.iloc[360:].notna().all()


def test_low_volatility_needs_a_full_window_of_history() -> None:
    prices = _wiggly(300)
    close = frame({"OLD": prices, "NEW": [np.nan] * 100 + prices[100:]})
    volatility = low_volatility(close)
    # NEW first trades on row 100: no value until 126 returns later, however clean its data.
    assert volatility["NEW"].iloc[:226].isna().all()
    assert volatility["NEW"].iloc[226:].notna().all()
    assert low_volatility(frame({"A": _wiggly(120)}))["A"].isna().all()


def test_one_missing_bar_does_not_remove_a_stock_from_the_composite_for_months(
    stocks, rules
) -> None:
    ticker = stocks.close.columns[0]
    close, volume = stocks.close.copy(), stocks.volume.copy()
    close.loc[close.index[300], ticker] = np.nan
    volume.loc[volume.index[300], ticker] = np.nan
    whole = build_scores(stocks.close, eligible_mask(stocks.close, stocks.volume, rules))
    holed = build_scores(close, eligible_mask(close, volume, rules))
    lost = whole[COMPOSITE][ticker].notna() & holed[COMPOSITE][ticker].isna()
    # The bar itself, the liquidity window behind it, and two momentum look-backs: weeks, not
    # the half year a strict 126-day volatility window used to cost.
    assert 0 < lost.sum() <= rules.liquidity_window_days + 2
