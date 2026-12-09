"""The backtest: long-only weights, lagged trading, cost accounting, no look-ahead."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from pipeline.backtest.engine import (
    BacktestConfig,
    benchmark_values,
    rebalance_schedule,
    run_backtest,
    target_weights,
)
from pipeline.backtest.metrics import excess_summary, total_return
from pipeline.factors.cross_section import COMPOSITE, build_scores
from pipeline.universe import eligible_mask
from tests.conftest import frame, shock_after


def test_target_weights_are_equal_across_top_names() -> None:
    weights = target_weights(pd.Series({"A": 0.1, "B": 0.9, "C": 0.5, "D": -1.0}), top_n=2)
    assert weights.to_dict() == {"A": 0.0, "B": 0.5, "C": 0.5, "D": 0.0}


def test_target_weights_leave_shortfall_in_cash() -> None:
    weights = target_weights(pd.Series({"A": 1.0, "B": np.nan, "C": np.nan}), top_n=4)
    assert weights["A"] == 0.25
    assert weights.sum() == 0.25


def test_target_weights_never_pick_unscored_names() -> None:
    weights = target_weights(pd.Series({"A": np.nan, "B": -5.0}), top_n=2)
    assert weights["A"] == 0.0
    assert weights["B"] == 0.5


def test_target_weights_break_ties_by_ticker() -> None:
    weights = target_weights(pd.Series({"Z": 1.0, "M": 1.0, "A": 1.0}), top_n=2)
    assert sorted(weights[weights > 0].index) == ["A", "M"]


def test_target_weights_all_cash_when_nothing_is_scored() -> None:
    assert target_weights(pd.Series({"A": np.nan}), top_n=3).sum() == 0.0


@pytest.mark.parametrize(
    "options",
    [{"trade_lag": 0}, {"top_n": 0}, {"rebalance_every": 0}, {"cost_bps": -1.0}],
)
def test_config_rejects_impossible_settings(options: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        BacktestConfig(**options)


def test_schedule_starts_at_first_score_and_trades_after_the_signal() -> None:
    scores = frame({"A": [np.nan, np.nan, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]})
    schedule = rebalance_schedule(scores, rebalance_every=3, trade_lag=1)
    days = scores.index
    assert schedule == [(days[2], days[3]), (days[5], days[6])]
    assert all(trade > signal for signal, trade in schedule)


def test_schedule_is_empty_without_scores() -> None:
    assert rebalance_schedule(frame({"A": [np.nan] * 4}), 2, 1) == []


def test_backtest_follows_the_chosen_stock_from_the_day_after_the_trade() -> None:
    close = frame({"UP": [10.0, 10.0, 11.0, 12.1], "FLAT": [5.0, 5.0, 5.0, 5.0]})
    scores = frame({"UP": [1.0] * 4, "FLAT": [0.0] * 4})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=10, cost_bps=0))
    # Signal on day 0 (the stake still in cash), bought at the close of day 1, then +10% on
    # each of days 2 and 3.
    assert result.values.index[0] == close.index[0]
    assert result.first_trade_date == close.index[1]
    assert list(result.values) == pytest.approx([1.0, 1.0, 1.1, 1.21])


def test_return_on_the_trade_day_itself_is_not_earned() -> None:
    close = frame({"JUMP": [10.0, 20.0, 20.0], "FLAT": [5.0, 5.0, 5.0]})
    scores = frame({"JUMP": [1.0] * 3, "FLAT": [0.0] * 3})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=10, cost_bps=0))
    # The doubling happens between the signal close and the trade close: missed entirely.
    assert list(result.values) == pytest.approx([1.0, 1.0, 1.0])


def test_buy_and_hold_weights_drift_with_prices() -> None:
    close = frame({"A": [10.0, 10.0, 20.0], "B": [10.0, 10.0, 10.0]})
    scores = frame({"A": [1.0] * 3, "B": [1.0] * 3})
    result = run_backtest(close, scores, BacktestConfig(top_n=2, rebalance_every=10, cost_bps=0))
    assert result.values.iloc[-1] == pytest.approx(0.5 * 2 + 0.5 * 1)


def test_first_purchase_costs_the_rate_on_the_whole_stake() -> None:
    close = frame({"A": [10.0, 10.0, 10.0]})
    scores = frame({"A": [1.0] * 3})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=10, cost_bps=25))
    assert result.turnover.iloc[0] == pytest.approx(1.0)
    assert result.costs.iloc[0] == pytest.approx(0.0025)
    assert list(result.values) == pytest.approx([1.0, 0.9975, 0.9975])


def test_full_switch_pays_cost_on_the_sale_and_the_purchase() -> None:
    close = frame({"A": [10.0] * 5, "B": [10.0] * 5})
    scores = frame({"A": [1.0, 1.0, 0.0, 0.0, 0.0], "B": [0.0, 0.0, 1.0, 1.0, 1.0]})
    config = BacktestConfig(top_n=1, rebalance_every=2, cost_bps=100)
    result = run_backtest(close, scores, config)
    # Buy A (traded 1.0), then sell A and buy B (traded 2.0) on a stake already down 1%.
    assert list(result.turnover) == pytest.approx([1.0, 2.0])
    assert list(result.costs) == pytest.approx([0.01, 0.99 * 0.02])
    assert result.values.iloc[-1] == pytest.approx(0.99 * 0.98)


def test_unchanged_holding_trades_nothing_and_costs_nothing() -> None:
    close = frame({"A": [10.0, 11.0, 12.0, 13.0, 14.0], "B": [5.0] * 5})
    scores = frame({"A": [1.0] * 5, "B": [0.0] * 5})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=2, cost_bps=50))
    assert list(result.turnover.iloc[1:]) == pytest.approx([0.0])
    assert list(result.costs.iloc[1:]) == pytest.approx([0.0])


def test_rebalance_back_to_equal_weight_trades_only_the_drift() -> None:
    close = frame({"A": [10.0, 10.0, 30.0, 30.0], "B": [10.0, 10.0, 10.0, 10.0]})
    scores = frame({"A": [1.0] * 4, "B": [1.0] * 4})
    result = run_backtest(close, scores, BacktestConfig(top_n=2, rebalance_every=2, cost_bps=0))
    # After A triples the weights are 0.75 / 0.25; back to 0.5 / 0.5 trades 0.25 each way.
    assert result.turnover.iloc[1] == pytest.approx(0.5)


def test_costs_only_ever_reduce_the_result(stocks, rules) -> None:
    scores = build_scores(stocks.close, eligible_mask(stocks.close, stocks.volume, rules))
    free = run_backtest(stocks.close, scores[COMPOSITE], BacktestConfig(top_n=5, cost_bps=0))
    paid = run_backtest(stocks.close, scores[COMPOSITE], BacktestConfig(top_n=5, cost_bps=30))
    assert paid.values.iloc[-1] < free.values.iloc[-1]
    pd.testing.assert_frame_equal(paid.weights, free.weights)


def test_weights_are_long_only_unlevered_and_inside_the_universe(stocks, rules) -> None:
    eligible = eligible_mask(stocks.close, stocks.volume, rules)
    scores = build_scores(stocks.close, eligible)[COMPOSITE]
    result = run_backtest(stocks.close, scores, BacktestConfig(top_n=5, rebalance_every=10))
    assert (result.weights >= 0).all(axis=None)
    assert (result.weights.sum(axis=1) <= 1.0 + 1e-12).all()
    for trade_date, weights in result.weights.iterrows():
        held = weights[weights > 0].index
        assert eligible.loc[result.signal_dates[trade_date], held].all()


def test_every_trade_happens_after_its_signal(stocks, rules) -> None:
    scores = build_scores(stocks.close, eligible_mask(stocks.close, stocks.volume, rules))
    result = run_backtest(stocks.close, scores[COMPOSITE], BacktestConfig(trade_lag=2))
    assert (result.signal_dates.index > result.signal_dates).all()
    gaps = [
        stocks.close.index.get_loc(trade) - stocks.close.index.get_loc(signal)
        for trade, signal in result.signal_dates.items()
    ]
    assert set(gaps) == {2}


def test_future_prices_cannot_change_past_weights_or_values(stocks, rules) -> None:
    """Rerun the whole chain on data altered after a cut-off; the past must not move."""
    cut = 350
    config = BacktestConfig(top_n=5, rebalance_every=10)

    def run(close: pd.DataFrame, volume: pd.DataFrame):
        scores = build_scores(close, eligible_mask(close, volume, rules))[COMPOSITE]
        return run_backtest(close, scores, config)

    before = run(stocks.close, stocks.volume)
    after = run(shock_after(stocks.close, cut, 8), shock_after(stocks.volume, cut, 9))
    cut_date = stocks.close.index[cut]

    decided = before.signal_dates[before.signal_dates <= cut_date].index
    assert len(decided) > 3
    pd.testing.assert_frame_equal(before.weights.loc[decided], after.weights.loc[decided])
    pd.testing.assert_series_equal(before.values.loc[:cut_date], after.values.loc[:cut_date])
    assert not np.isclose(before.values.iloc[-1], after.values.iloc[-1])


def test_future_scores_cannot_change_past_weights() -> None:
    close = frame({"A": [10.0] * 8, "B": [10.0] * 8})
    scores = frame({"A": [1.0] * 8, "B": [0.0] * 8})
    altered = scores.copy()
    altered.iloc[5:] = [0.0, 1.0]
    config = BacktestConfig(top_n=1, rebalance_every=2, cost_bps=0)
    before, after = run_backtest(close, scores, config), run_backtest(close, altered, config)
    early = before.signal_dates[before.signal_dates < close.index[5]].index
    pd.testing.assert_frame_equal(before.weights.loc[early], after.weights.loc[early])


def test_held_name_that_never_trades_again_is_carried_at_its_last_price() -> None:
    close = frame({"A": [10.0, 10.0, np.nan, np.nan]})
    scores = frame({"A": [1.0] * 4})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=10, cost_bps=0))
    # A known limit, not a feature: no delisting loss is ever booked.
    assert list(result.values) == pytest.approx([1.0, 1.0, 1.0, 1.0])


def test_name_that_stops_trading_is_sold_at_its_last_price_at_the_next_rebalance() -> None:
    close = frame({"GONE": [10.0, 10.0, 5.0, np.nan, np.nan, np.nan], "LIVE": [20.0] * 6})
    scores = frame({"GONE": [1.0, 1.0, 1.0, np.nan, np.nan, np.nan], "LIVE": [0.0] * 6})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=3, cost_bps=0))
    # Bought at 10, last seen at 5, swapped for LIVE on day 4 as if 5 were still obtainable.
    assert result.weights.iloc[-1].to_dict() == {"GONE": 0.0, "LIVE": 1.0}
    assert list(result.values) == pytest.approx([1.0, 1.0, 0.5, 0.5, 0.5, 0.5])


def test_backtest_rejects_misaligned_inputs() -> None:
    close = frame({"A": [1.0, 2.0]})
    with pytest.raises(ValueError, match="same dates and tickers"):
        run_backtest(close, frame({"B": [1.0, 2.0]}), BacktestConfig())


def test_backtest_rejects_scores_that_are_all_missing() -> None:
    close = frame({"A": [1.0, 2.0]})
    with pytest.raises(ValueError, match="nothing to backtest"):
        run_backtest(close, close * np.nan, BacktestConfig())


def test_two_sided_annual_turnover_matches_hand_calculation() -> None:
    close = frame({"A": [10.0] * 253})
    scores = frame({"A": [1.0] * 253})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=500, cost_bps=0))
    # One purchase of the whole stake, over the calendar time the value series covers.
    years = (close.index[-1] - close.index[0]).days / 365.25
    assert result.annual_turnover_two_sided() == pytest.approx(1.0 / years)


def test_benchmark_is_rebased_to_the_portfolio_start() -> None:
    days = pd.bdate_range("2020-01-01", periods=4)
    benchmark = pd.Series([50.0, 100.0, 110.0, 99.0], index=days)
    portfolio = pd.Series([1.0, 1.0, 1.0], index=days[1:])
    assert list(benchmark_values(benchmark, portfolio)) == pytest.approx([1.0, 1.1, 0.99])


def test_benchmark_with_gaps_is_rejected() -> None:
    days = pd.bdate_range("2020-01-01", periods=3)
    benchmark = pd.Series([100.0, np.nan, 110.0], index=days)
    with pytest.raises(ValueError, match="missing prices"):
        benchmark_values(benchmark, pd.Series([1.0, 1.0, 1.0], index=days))


def _held_from_day_zero(prices: list[float]) -> pd.DataFrame:
    """Scores that select A on day 0 only, so one purchase is held to the end."""
    return frame({"A": [1.0] + [np.nan] * (len(prices) - 1)})


def test_price_gap_in_a_held_name_shows_the_loss_when_the_price_returns() -> None:
    prices = [100.0, 100.0, 100.0, np.nan, 50.0, 50.0, 50.0, 50.0]
    config = BacktestConfig(top_n=1, rebalance_every=100, cost_bps=0)
    result = run_backtest(frame({"A": prices}), _held_from_day_zero(prices), config)
    # Carried at 100 through the missing day, then marked to 50 the day the price is back.
    assert list(result.values) == pytest.approx([1.0, 1.0, 1.0, 1.0, 0.5, 0.5, 0.5, 0.5])


def test_price_gap_in_a_held_name_shows_the_gain_when_the_price_returns() -> None:
    prices = [100.0, 100.0, np.nan, np.nan, 150.0, 150.0]
    config = BacktestConfig(top_n=1, rebalance_every=100, cost_bps=0)
    result = run_backtest(frame({"A": prices}), _held_from_day_zero(prices), config)
    assert result.values.iloc[-1] == pytest.approx(1.5)


def test_price_missing_on_the_trade_date_still_books_the_later_move() -> None:
    prices = [100.0, np.nan, 50.0, 50.0, 50.0]
    config = BacktestConfig(top_n=1, rebalance_every=100, cost_bps=0)
    result = run_backtest(frame({"A": prices}), _held_from_day_zero(prices), config)
    # No price on the trade date: the purchase is booked at the last valid price, 100.
    assert result.values.iloc[-1] == pytest.approx(0.5)


def test_gap_handling_does_not_read_the_price_after_the_gap_early() -> None:
    prices = [100.0, 100.0, np.nan, np.nan, 50.0]
    config = BacktestConfig(top_n=1, rebalance_every=100, cost_bps=0)
    result = run_backtest(frame({"A": prices}), _held_from_day_zero(prices), config)
    # Nothing is known during the gap, so the value must stay put until the price is back.
    assert list(result.values.iloc[:-1]) == pytest.approx([1.0, 1.0, 1.0, 1.0])


def test_values_start_at_the_whole_stake_before_the_first_trade_costs() -> None:
    close = frame({"A": [10.0, 10.0, 10.0]})
    scores = frame({"A": [1.0] * 3})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=10, cost_bps=25))
    # Day 0: the stake in cash. Day 1: the purchase, paying 25 bps of the stake.
    assert result.values.index[0] == close.index[0]
    assert result.first_trade_date == close.index[1]
    assert list(result.values) == pytest.approx([1.0, 0.9975, 0.9975])
    assert total_return(result.values) == pytest.approx(-0.0025)


def test_excess_return_includes_the_first_trade_costs() -> None:
    close = frame({"A": [10.0] * 4})
    scores = frame({"A": [1.0] * 4})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=10, cost_bps=25))
    benchmark = benchmark_values(pd.Series(50.0, index=close.index), result.values)
    # Flat stock, flat benchmark: the only difference is the cost of getting invested.
    assert benchmark.iloc[0] == result.values.iloc[0] == 1.0
    excess = excess_summary(result.values, benchmark)
    assert excess["excess_total_return"] == pytest.approx(-0.0025)


def test_turnover_headline_is_one_way_and_leaves_out_the_initial_build() -> None:
    close = frame({"A": [10.0] * 5, "B": [10.0] * 5})
    scores = frame({"A": [1.0, 1.0, 0.0, 0.0, 0.0], "B": [0.0, 0.0, 1.0, 1.0, 1.0]})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=2, cost_bps=0))
    # Buy A (the initial build), then one full switch from A to B.
    assert list(result.turnover) == pytest.approx([1.0, 2.0])
    years = (close.index[-1] - close.index[0]).days / 365.25
    assert result.annual_turnover_one_way() == pytest.approx(1.0 / years)
    assert result.annual_turnover_two_sided() == pytest.approx(3.0 / years)


def test_buy_and_hold_has_zero_one_way_turnover() -> None:
    close = frame({"A": [10.0] * 30})
    scores = frame({"A": [1.0] * 30})
    result = run_backtest(close, scores, BacktestConfig(top_n=1, rebalance_every=500, cost_bps=0))
    assert result.annual_turnover_one_way() == 0.0
    assert result.annual_turnover_two_sided() > 0.0
