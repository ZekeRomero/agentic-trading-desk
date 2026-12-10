"""Delisting returns: validated at the boundary, applied on the bar after a stock's last close.

Every number here is typed in by hand or comes from the SYNTHETIC generator.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from pipeline.backtest.engine import BacktestConfig, run_backtest
from pipeline.delisting import delisting_exits, with_delisting_proceeds
from pipeline.factors.evaluate import forward_returns
from pipeline.ingest import SYNTHETIC_BENCHMARK, SyntheticPriceSource, to_panel, validate_bars
from tests.conftest import frame, shock_after


def long_bars(rows: list[tuple[str, str, float, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["date", "ticker", "close", "volume", "delist_return"])


# Boundary validation


def test_delist_return_is_kept_when_supplied() -> None:
    clean = validate_bars(
        long_bars(
            [
                ("2020-01-01", "A", 10.0, 100.0, np.nan),
                ("2020-01-02", "A", 8.0, 100.0, -0.25),
            ]
        )
    )
    assert list(clean.columns) == ["date", "ticker", "close", "volume", "delist_return"]
    assert clean["delist_return"].iloc[-1] == -0.25


def test_delist_return_must_sit_on_the_last_bar() -> None:
    rows = [("2020-01-01", "A", 10.0, 100.0, -0.25), ("2020-01-02", "A", 8.0, 100.0, np.nan)]
    with pytest.raises(ValueError, match="last bar"):
        validate_bars(long_bars(rows))


@pytest.mark.parametrize("value", [-1.5, np.inf])
def test_delist_return_must_be_a_possible_return(value: float) -> None:
    with pytest.raises(ValueError, match="delist_return"):
        validate_bars(long_bars([("2020-01-01", "A", 10.0, 100.0, value)]))


def test_panel_carries_delist_returns_and_drops_them_with_the_benchmark() -> None:
    rows = [
        ("2020-01-01", "A", 10.0, 1.0, np.nan),
        ("2020-01-02", "A", 8.0, 1.0, -0.5),
        ("2020-01-01", "B", 5.0, 1.0, np.nan),
        ("2020-01-02", "B", 5.0, 1.0, np.nan),
        ("2020-01-03", "B", 5.0, 1.0, np.nan),
    ]
    panel = to_panel(long_bars(rows))
    assert panel.delist_return is not None
    assert panel.delist_return.loc["2020-01-02", "A"] == -0.5
    assert list(panel.without("B").delist_return.columns) == ["A"]


def test_bars_without_the_column_give_a_panel_without_delistings() -> None:
    rows = [("2020-01-01", "A", 10.0, 1.0)]
    panel = to_panel(pd.DataFrame(rows, columns=["date", "ticker", "close", "volume"]))
    assert panel.delist_return is None


# The price path after the last bar


def test_proceeds_replace_the_missing_prices_after_the_last_bar() -> None:
    close = frame({"A": [10.0, 8.0, np.nan, np.nan], "B": [1.0, 1.0, 1.0, 1.0]})
    delist = frame({"A": [np.nan, -0.5, np.nan, np.nan], "B": [np.nan] * 4})
    extended = with_delisting_proceeds(close, delist)
    assert list(extended["A"]) == [10.0, 8.0, 4.0, 4.0]
    pd.testing.assert_series_equal(extended["B"], close["B"])


def test_exit_is_the_row_after_the_last_bar() -> None:
    close = frame({"A": [10.0, 8.0, np.nan], "B": [1.0, 1.0, 1.0]})
    delist = frame({"A": [np.nan, -0.5, np.nan], "B": [np.nan, np.nan, -0.1]})
    # B delists on the last row of the data, so there is no row to book it on.
    assert delisting_exits(close, delist) == {"A": close.index[2]}


# Backtest


def test_held_delisted_name_books_its_delisting_return_then_sits_in_cash() -> None:
    close = frame({"A": [10.0, 10.0, 8.0, np.nan, np.nan]})
    delist = frame({"A": [np.nan, np.nan, -0.5, np.nan, np.nan]})
    scores = frame({"A": [1.0] * 5})
    config = BacktestConfig(top_n=1, rebalance_every=10, cost_bps=0)
    result = run_backtest(close, scores, config, delist_return=delist)
    # Bought at 10 on day 1, 8 on day 2 (-20%), delisting proceeds 4 on day 3 (-50%).
    assert list(result.values) == pytest.approx([1.0, 1.0, 0.8, 0.4, 0.4])


def test_delisted_name_is_never_bought_after_it_exits() -> None:
    close = frame({"GONE": [10.0, 10.0, np.nan, np.nan, np.nan], "LIVE": [20.0] * 5})
    delist = frame({"GONE": [np.nan, -0.3, np.nan, np.nan, np.nan], "LIVE": [np.nan] * 5})
    # Hand-made scores that (wrongly) still rank GONE first after it delisted.
    scores = frame(
        {"GONE": [np.nan, np.nan, 1.0, 1.0, 1.0], "LIVE": [np.nan, np.nan, 0.0, 0.0, 0.0]}
    )
    config = BacktestConfig(top_n=1, rebalance_every=10, cost_bps=0)
    result = run_backtest(close, scores, config, delist_return=delist)
    assert result.weights.iloc[0]["GONE"] == 0.0


def test_delisting_after_a_cutoff_cannot_change_values_before_it() -> None:
    close = frame({"A": [10.0, 11.0, 12.0, 13.0, 9.0, np.nan], "B": [5.0] * 6})
    scores = frame({"A": [1.0] * 6, "B": [0.0] * 6})
    mild = frame({"A": [np.nan] * 4 + [-0.1, np.nan], "B": [np.nan] * 6})
    harsh = frame({"A": [np.nan] * 4 + [-0.9, np.nan], "B": [np.nan] * 6})
    config = BacktestConfig(top_n=1, rebalance_every=2, cost_bps=0)
    first = run_backtest(close, scores, config, delist_return=mild).values
    second = run_backtest(close, scores, config, delist_return=harsh).values
    pd.testing.assert_series_equal(first.iloc[:5], second.iloc[:5])
    assert second.iloc[-1] < first.iloc[-1]


def test_future_prices_cannot_change_past_values_with_delistings() -> None:
    source = SyntheticPriceSource(seed=5, n_tickers=20, n_days=300, delist_fraction=0.2)
    panel = to_panel(source.daily_bars()).without(SYNTHETIC_BENCHMARK)
    scores = -panel.close.pct_change(fill_method=None).rolling(20).std()
    config = BacktestConfig(top_n=3, rebalance_every=10, cost_bps=0)
    cutoff = 200
    before = run_backtest(panel.close, scores, config, delist_return=panel.delist_return)
    shocked = shock_after(panel.close, cutoff)
    after = run_backtest(shocked, scores, config, delist_return=panel.delist_return)
    up_to = panel.close.index[cutoff]
    pd.testing.assert_series_equal(before.values.loc[:up_to], after.values.loc[:up_to])


# Forward returns used by factor evaluation


def test_forward_return_through_a_delisting_uses_the_proceeds() -> None:
    close = frame({"A": [10.0, 10.0, 8.0, np.nan, np.nan]})
    delist = frame({"A": [np.nan, np.nan, -0.5, np.nan, np.nan]})
    forward = forward_returns(close, horizon=2, lag=1, delist_return=delist)
    # Entry at day 1 (10), exit at day 3 = 8 x (1 - 0.5) = 4, so -60%.
    assert forward["A"].iloc[0] == pytest.approx(-0.6)
    # Without the delisting return the period is silently dropped.
    assert np.isnan(forward_returns(close, horizon=2, lag=1)["A"].iloc[0])


def test_forward_return_cannot_enter_after_the_delisting() -> None:
    close = frame({"A": [10.0, 8.0, np.nan, np.nan, np.nan]})
    delist = frame({"A": [np.nan, -0.5, np.nan, np.nan, np.nan]})
    forward = forward_returns(close, horizon=1, lag=1, delist_return=delist)
    assert forward["A"].iloc[1:].isna().all()


# Synthetic delistings and the survivorship bias they expose


def test_synthetic_delistings_are_seeded_and_leave_other_prices_alone() -> None:
    plain = SyntheticPriceSource(seed=3, n_tickers=20, n_days=200, delist_fraction=0.0)
    with_exits = SyntheticPriceSource(seed=3, n_tickers=20, n_days=200, delist_fraction=0.2)
    bars = with_exits.daily_bars()
    pd.testing.assert_frame_equal(bars, with_exits.daily_bars())
    delisted = set(bars.loc[bars["delist_return"].notna(), "ticker"])
    assert len(delisted) == 4
    survivors = bars[~bars["ticker"].isin(delisted)].reset_index(drop=True)
    reference = plain.daily_bars()
    reference = reference[~reference["ticker"].isin(delisted)].reset_index(drop=True)
    pd.testing.assert_frame_equal(survivors, reference)


def test_survivorship_bias_is_measurable_on_synthetic_data() -> None:
    """Mean 21-day forward return: all names with proceeds vs survivors only.

    A price file that lists only today's survivors drops the delisted names
    and their delisting losses; on this SYNTHETIC data that raises the
    measured mean. The size of the gap says nothing about real markets.
    """
    source = SyntheticPriceSource(seed=7, n_tickers=100, n_days=600, delist_fraction=0.2)
    panel = to_panel(source.daily_bars()).without(SYNTHETIC_BENCHMARK)
    delisted = panel.delist_return.columns[panel.delist_return.notna().any()]
    forward = forward_returns(panel.close, 21, 1, delist_return=panel.delist_return)
    sampled = forward.iloc[::21]
    with_delisted = float(np.nanmean(sampled.to_numpy()))
    survivors_only = float(np.nanmean(sampled.drop(columns=delisted).to_numpy()))
    dropped_silently = float(np.nanmean(forward_returns(panel.close, 21, 1).iloc[::21].to_numpy()))
    assert len(delisted) == 20
    assert survivors_only > with_delisted
    assert dropped_silently > with_delisted
