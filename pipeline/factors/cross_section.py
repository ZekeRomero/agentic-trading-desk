"""Cross-sectional scoring: compare each stock with its peers on the same date.

All operations work row by row, so a date's scores depend only on that date's
raw factor values.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from pipeline.factors.price import FACTORS

COMPOSITE = "composite"


def apply_universe(raw: pd.DataFrame, eligible: pd.DataFrame) -> pd.DataFrame:
    """Blank out ineligible names first, so they cannot shift the peer mean or be ranked."""
    return raw.where(eligible.reindex_like(raw).fillna(False).astype(bool))


def zscore(values: pd.DataFrame, clip: float = 3.0) -> pd.DataFrame:
    """Standardise each date across tickers and cap extremes.

    Capping stops one outlier from dominating a composite. A date where every
    name has the same value carries no ranking information and comes back NaN.
    """
    mean = values.mean(axis=1)
    spread = values.std(axis=1, ddof=0).replace(0.0, np.nan)
    return values.sub(mean, axis=0).div(spread, axis=0).clip(-clip, clip)


def rank_pct(values: pd.DataFrame) -> pd.DataFrame:
    """Percentile rank within each date: (0, 1], highest value nearest 1, ties share a rank."""
    return values.rank(axis=1, pct=True)


def composite(zscores: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Equal-weight average of z-scores, defined only where every component is.

    Requiring all components keeps a stock from ranking highly on the strength
    of one factor merely because the others are not available yet.
    """
    if not zscores:
        raise ValueError("at least one factor is required")
    frames = list(zscores.values())
    total = frames[0].copy()
    for frame in frames[1:]:
        total = total.add(frame)
    return total / len(frames)


def build_scores(close: pd.DataFrame, eligible: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Z-score every registered factor inside the eligible universe and add the composite."""
    scores = {
        name: zscore(apply_universe(factor(close), eligible)) for name, factor in FACTORS.items()
    }
    scores[COMPOSITE] = composite(scores)
    return scores
