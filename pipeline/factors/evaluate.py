"""Does a factor line up with what happened next?

Three questions, each answered on non-overlapping periods so the statistics are
not inflated by counting the same days several times:
  * information coefficient: do higher scores go with higher later returns?
  * quantile returns: is the relationship spread across the range or absent?
  * turnover: how much would following the factor make a portfolio trade?
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from pipeline.delisting import with_delisting_proceeds


@dataclass(frozen=True)
class ICSummary:
    """Summary of per-period rank correlations."""

    periods: int
    mean: float
    std: float
    t_stat: float
    hit_rate: float


@dataclass(frozen=True)
class FactorEvaluation:
    """Everything the report shows for one factor."""

    horizon_days: int
    lag_days: int
    quantiles: int
    ic: ICSummary
    mean_return_by_quantile: dict[int, float]
    top_minus_bottom: float
    top_quantile_turnover: float
    rank_autocorrelation: float

    def to_dict(self) -> dict[str, object]:
        """Plain data for the JSON report."""
        return asdict(self)


def forward_returns(
    close: pd.DataFrame,
    horizon: int,
    lag: int = 1,
    delist_return: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return earned from the close `lag` days after t to `horizon` days after that.

    The lag matters: a score computed from the close on t cannot be traded at
    that same close, so measuring from t itself would credit the factor with a
    day nobody could have captured.

    With `delist_return`, a stock that delists inside the period ends it at
    its delisting proceeds (last close x (1 + delisting return)), the same
    value the backtest books. Without it, or for a stock that stops trading
    with no delisting return, a missing price at either end of the period
    means no forward return and the name drops out of that period, while the
    backtest keeps holding it at its last valid price.
    """
    if horizon < 1 or lag < 0:
        raise ValueError("horizon must be at least 1 and lag at least 0")
    exit_prices = close
    if delist_return is not None:
        exit_prices = with_delisting_proceeds(close, delist_return.reindex_like(close))
    return exit_prices.shift(-(lag + horizon)) / close.shift(-lag) - 1.0


def sample_periods(factor: pd.DataFrame, horizon: int, lag: int) -> pd.DatetimeIndex:
    """Every `horizon`-th date from the first scored date, keeping only complete periods."""
    scored = np.flatnonzero(factor.notna().any(axis=1).to_numpy())
    if scored.size == 0:
        return factor.index[:0]
    last_start = len(factor.index) - lag - horizon
    return factor.index[range(int(scored[0]), max(last_start, 0), horizon)]


def information_coefficient(
    factor: pd.DataFrame, forward: pd.DataFrame, min_names: int = 5
) -> pd.Series:
    """Spearman rank correlation between score and forward return on each date.

    Ranks are used so a few extreme returns cannot drive the result. Dates with
    fewer than `min_names` paired observations are NaN: a correlation over a
    handful of stocks is not worth reporting.
    """
    paired = factor.notna() & forward.notna()
    factor_ranks = factor.where(paired).rank(axis=1)
    forward_ranks = forward.where(paired).rank(axis=1)
    ic = factor_ranks.corrwith(forward_ranks, axis=1)
    return ic.where(paired.sum(axis=1) >= min_names)


def summarise_ic(ic: pd.Series) -> ICSummary:
    """Mean, dispersion, t-statistic of the mean, and share of periods with a positive IC.

    The t-statistic is the plain one-sample statistic: it assumes the periods
    are independent and is not adjusted for the number of factors or settings
    tried. Serial correlation between periods, or picking the best of several
    factors, makes it overstate the evidence.
    """
    valid = ic.dropna()
    count = len(valid)
    if count == 0:
        return ICSummary(0, math.nan, math.nan, math.nan, math.nan)
    mean = float(valid.mean())
    std = float(valid.std(ddof=1)) if count > 1 else math.nan
    t_stat = mean / (std / math.sqrt(count)) if count > 1 and std > 0 else math.nan
    return ICSummary(count, mean, std, t_stat, float((valid > 0).mean()))


def assign_quantiles(factor: pd.DataFrame, quantiles: int) -> pd.DataFrame:
    """Bucket each date's scores into equal-count groups, 1 = lowest, `quantiles` = highest.

    Dates with fewer scored names than buckets are left unassigned.
    """
    if quantiles < 2:
        raise ValueError("quantiles must be at least 2")
    position = factor.rank(axis=1, method="first", pct=True)
    buckets = np.ceil(position * quantiles).clip(1, quantiles)
    enough = factor.notna().sum(axis=1) >= quantiles
    return buckets.where(enough, axis=0)


def quantile_returns(factor: pd.DataFrame, forward: pd.DataFrame, quantiles: int) -> pd.DataFrame:
    """Equal-weight mean forward return of each bucket on each date (dates by bucket)."""
    buckets = assign_quantiles(factor.where(forward.notna()), quantiles)
    columns = {
        bucket: forward.where(buckets == bucket).mean(axis=1) for bucket in range(1, quantiles + 1)
    }
    return pd.DataFrame(columns)


def top_quantile_turnover(factor: pd.DataFrame, quantiles: int) -> pd.Series:
    """Share of each period's top bucket that was not in the top bucket the period before."""
    in_top = assign_quantiles(factor, quantiles) == quantiles
    newcomers = (in_top & ~in_top.shift(1, fill_value=False)).sum(axis=1)
    size = in_top.sum(axis=1)
    turnover = newcomers / size.where(size > 0)
    return turnover.iloc[1:]


def rank_autocorrelation(factor: pd.DataFrame) -> pd.Series:
    """Rank correlation of each period's scores with the previous period's.

    Near 1 means the ranking is stable and cheap to follow; near 0 means it
    reshuffles every period.
    """
    ranks = factor.rank(axis=1)
    return ranks.corrwith(ranks.shift(1), axis=1).iloc[1:]


def _mean_or_nan(values: pd.Series) -> float:
    """Mean that stays NaN, rather than raising or warning, when nothing is valid."""
    valid = values.dropna()
    return float(valid.mean()) if len(valid) else math.nan


def evaluate_factor(
    factor: pd.DataFrame,
    close: pd.DataFrame,
    horizon: int = 21,
    quantiles: int = 5,
    lag: int = 1,
    delist_return: pd.DataFrame | None = None,
) -> FactorEvaluation:
    """Run every diagnostic for one factor on non-overlapping `horizon`-day periods."""
    periods = sample_periods(factor, horizon, lag)
    sampled_factor = factor.loc[periods]
    sampled_forward = forward_returns(close, horizon, lag, delist_return).loc[periods]
    by_quantile = quantile_returns(sampled_factor, sampled_forward, quantiles)
    means = {int(bucket): _mean_or_nan(by_quantile[bucket]) for bucket in by_quantile.columns}
    return FactorEvaluation(
        horizon_days=horizon,
        lag_days=lag,
        quantiles=quantiles,
        ic=summarise_ic(information_coefficient(sampled_factor, sampled_forward)),
        mean_return_by_quantile=means,
        top_minus_bottom=_mean_or_nan(by_quantile[quantiles] - by_quantile[1]),
        top_quantile_turnover=_mean_or_nan(top_quantile_turnover(sampled_factor, quantiles)),
        rank_autocorrelation=_mean_or_nan(rank_autocorrelation(sampled_factor)),
    )
