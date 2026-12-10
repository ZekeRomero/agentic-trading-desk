"""Unadjusted closes and volumes feed the universe screen; adjusted closes feed returns."""

from __future__ import annotations

import pandas as pd
import pytest

from pipeline.ingest import to_panel, validate_bars
from pipeline.universe import UniverseRules, eligible_mask, screen_inputs

RULES = UniverseRules(min_price=5.0, min_median_dollar_volume=1000.0, liquidity_window_days=1)


def bars_with_unadjusted(adjusted: list[float], unadjusted: list[float]) -> pd.DataFrame:
    dates = pd.bdate_range("2020-01-01", periods=len(adjusted))
    return pd.DataFrame(
        {
            "date": dates,
            "ticker": "A",
            "close": adjusted,
            "volume": [1000.0] * len(adjusted),
            "unadjusted_close": unadjusted,
            "unadjusted_volume": [500.0] * len(adjusted),
        }
    )


def test_unadjusted_columns_must_come_together() -> None:
    table = bars_with_unadjusted([10.0], [20.0]).drop(columns="unadjusted_volume")
    with pytest.raises(ValueError, match="together"):
        validate_bars(table)


def test_unadjusted_close_must_be_positive() -> None:
    with pytest.raises(ValueError, match="unadjusted"):
        validate_bars(bars_with_unadjusted([10.0], [0.0]))


def test_screen_uses_unadjusted_prices_when_supplied() -> None:
    # A 2-for-1 split later halves the adjusted history to 4, under the $5 floor,
    # but the price a trader saw that day was 8.
    panel = to_panel(bars_with_unadjusted([4.0, 4.0], [8.0, 8.0]))
    close, volume = screen_inputs(panel)
    assert list(close["A"]) == [8.0, 8.0]
    assert list(volume["A"]) == [500.0, 500.0]
    assert eligible_mask(close, volume, RULES)["A"].all()
    assert not eligible_mask(panel.close, panel.volume, RULES)["A"].any()


def test_screen_falls_back_to_adjusted_prices() -> None:
    table = bars_with_unadjusted([4.0], [8.0]).drop(
        columns=["unadjusted_close", "unadjusted_volume"]
    )
    panel = to_panel(table)
    close, volume = screen_inputs(panel)
    assert close is panel.close
    assert volume is panel.volume


def test_later_adjustment_cannot_change_past_eligibility_with_unadjusted_prices() -> None:
    before = to_panel(bars_with_unadjusted([8.0, 8.0, 8.0], [8.0, 8.0, 8.0]))
    # A split on day 3 rescales the adjusted history; the unadjusted record is unchanged.
    after = to_panel(bars_with_unadjusted([4.0, 4.0, 4.0], [8.0, 8.0, 4.0]))
    first = eligible_mask(*screen_inputs(before), RULES)
    second = eligible_mask(*screen_inputs(after), RULES)
    pd.testing.assert_frame_equal(first.iloc[:2], second.iloc[:2])
