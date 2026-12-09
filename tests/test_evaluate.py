"""Factor evaluation on inputs small enough to check by hand."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from pipeline.factors.evaluate import (
    assign_quantiles,
    evaluate_factor,
    forward_returns,
    information_coefficient,
    quantile_returns,
    rank_autocorrelation,
    sample_periods,
    summarise_ic,
    top_quantile_turnover,
)
from tests.conftest import frame

SIX = ["A", "B", "C", "D", "E", "F"]


def row(values: list[float]) -> pd.DataFrame:
    return frame({ticker: [value] for ticker, value in zip(SIX, values, strict=True)})


def test_forward_return_matches_hand_calculation() -> None:
    close = frame({"A": [100.0, 110.0, 121.0, 133.1]})
    forward = forward_returns(close, horizon=2, lag=0)["A"]
    assert forward.iloc[0] == pytest.approx(0.21)
    assert forward.iloc[2:].isna().all()


def test_forward_return_starts_after_the_lag() -> None:
    close = frame({"A": [100.0, 200.0, 220.0, 220.0]})
    # With a one-day lag the jump from 100 to 200 is not earned: entry is at 200.
    assert forward_returns(close, horizon=1, lag=1)["A"].iloc[0] == pytest.approx(0.10)


def test_forward_return_rejects_bad_arguments() -> None:
    with pytest.raises(ValueError, match="horizon"):
        forward_returns(frame({"A": [1.0]}), horizon=0)


def test_ic_is_one_for_perfect_ranking_and_minus_one_for_reversed() -> None:
    forward = row([0.01, 0.02, 0.03, 0.04, 0.05, 0.06])
    assert information_coefficient(forward * 10, forward).iloc[0] == pytest.approx(1.0)
    assert information_coefficient(-forward, forward).iloc[0] == pytest.approx(-1.0)


def test_ic_depends_on_ranks_not_magnitudes() -> None:
    factor = row([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    forward = row([0.02, 0.01, 0.03, 0.04, 0.06, 0.05])
    stretched = np.exp(factor)
    plain = information_coefficient(factor, forward).iloc[0]
    assert information_coefficient(stretched, forward).iloc[0] == pytest.approx(plain)
    # Two adjacent swaps among six ranks: 1 - 6 * 4 / (6 * 35).
    assert plain == pytest.approx(1 - 24 / 210)


def test_ic_is_nan_with_too_few_names() -> None:
    factor = frame({"A": [1.0], "B": [2.0], "C": [3.0]})
    assert math.isnan(information_coefficient(factor, factor, min_names=5).iloc[0])


def test_ic_summary_matches_hand_calculation() -> None:
    summary = summarise_ic(pd.Series([0.1, 0.3, -0.1, 0.1]))
    spread = np.std([0.1, 0.3, -0.1, 0.1], ddof=1)
    assert summary.periods == 4
    assert summary.mean == pytest.approx(0.1)
    assert summary.std == pytest.approx(spread)
    assert summary.t_stat == pytest.approx(0.1 / (spread / 2))
    assert summary.hit_rate == pytest.approx(0.75)


def test_ic_summary_of_nothing_is_nan_not_an_error() -> None:
    summary = summarise_ic(pd.Series([np.nan, np.nan]))
    assert summary.periods == 0
    assert math.isnan(summary.mean)


def test_quantiles_are_equal_sized_and_ordered() -> None:
    buckets = assign_quantiles(row([6.0, 5.0, 4.0, 3.0, 2.0, 1.0]), quantiles=3).iloc[0]
    assert list(buckets) == [3, 3, 2, 2, 1, 1]


def test_quantiles_unassigned_when_fewer_names_than_buckets() -> None:
    assert assign_quantiles(frame({"A": [1.0], "B": [2.0]}), quantiles=5).isna().all(axis=None)


def test_quantile_returns_and_spread_match_hand_calculation() -> None:
    factor = row([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    forward = row([-0.02, 0.00, 0.01, 0.03, 0.04, 0.06])
    by_quantile = quantile_returns(factor, forward, quantiles=3).iloc[0]
    assert by_quantile[1] == pytest.approx(-0.01)
    assert by_quantile[2] == pytest.approx(0.02)
    assert by_quantile[3] == pytest.approx(0.05)


def test_top_quantile_turnover_counts_newcomers() -> None:
    factor = frame(
        {
            "A": [4.0, 4.0, 1.0],
            "B": [3.0, 3.0, 4.0],
            "C": [2.0, 2.0, 3.0],
            "D": [1.0, 1.0, 2.0],
        }
    )
    # Top half is {A, B}, then {A, B} again, then {B, C}: one of two names is new.
    assert list(top_quantile_turnover(factor, quantiles=2)) == [0.0, 0.5]


def test_rank_autocorrelation_is_one_when_ranking_never_changes() -> None:
    factor = frame({"A": [1.0, 10.0], "B": [2.0, 20.0], "C": [3.0, 30.0]})
    assert rank_autocorrelation(factor).iloc[0] == pytest.approx(1.0)


def test_sample_periods_do_not_overlap_and_are_complete() -> None:
    factor = frame({"A": [np.nan, np.nan] + [1.0] * 10})
    periods = sample_periods(factor, horizon=3, lag=1)
    positions = [factor.index.get_loc(day) for day in periods]
    assert positions == [2, 5]
    assert all(position + 1 + 3 < len(factor) for position in positions)


def test_sample_periods_empty_when_nothing_is_scored() -> None:
    assert len(sample_periods(frame({"A": [np.nan] * 5}), horizon=2, lag=1)) == 0


def test_evaluation_recognises_a_factor_built_from_the_future(stocks) -> None:
    """Sanity check of the wiring: a cheating factor must score a perfect IC."""
    cheat = forward_returns(stocks.close, horizon=10, lag=1)
    evaluation = evaluate_factor(cheat, stocks.close, horizon=10, quantiles=5, lag=1)
    assert evaluation.ic.mean == pytest.approx(1.0)
    assert evaluation.ic.hit_rate == 1.0
    assert evaluation.top_minus_bottom > 0
    quantile_means = list(evaluation.mean_return_by_quantile.values())
    assert quantile_means == sorted(quantile_means)


def test_evaluation_of_unscored_factor_returns_nan_fields(stocks) -> None:
    empty = stocks.close * np.nan
    evaluation = evaluate_factor(empty, stocks.close)
    assert evaluation.ic.periods == 0
    assert math.isnan(evaluation.top_minus_bottom)
