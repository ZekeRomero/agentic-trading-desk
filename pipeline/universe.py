"""The price and liquidity floor, applied before anything else sees a ticker."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml

from pipeline.ingest.base import PricePanel

DEFAULT_UNIVERSE_PATH = Path("config/universe.yaml")


@dataclass(frozen=True)
class UniverseRules:
    """Screening thresholds; see `config/universe.yaml` for what each one means."""

    min_price: float
    min_median_dollar_volume: float
    liquidity_window_days: int

    def __post_init__(self) -> None:
        if self.min_price < 0 or self.min_median_dollar_volume < 0:
            raise ValueError("universe floors cannot be negative")
        if self.liquidity_window_days < 1:
            raise ValueError("liquidity_window_days must be at least 1")


def load_universe_rules(path: Path = DEFAULT_UNIVERSE_PATH) -> UniverseRules:
    """Read the rules file; unknown or missing keys fail loudly so a typo cannot loosen a floor."""
    raw = yaml.safe_load(Path(path).read_text())
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a mapping of rule names to values")
    try:
        return UniverseRules(**raw)
    except TypeError as error:
        raise ValueError(f"{path} has missing or unknown keys: {error}") from error


def eligible_mask(close: pd.DataFrame, volume: pd.DataFrame, rules: UniverseRules) -> pd.DataFrame:
    """True where a ticker passes every floor on that date, using only data up to that date.

    A missing price or an incomplete liquidity window counts as not eligible:
    the screen has to prove a name is tradable, not assume it.

    "Only data up to that date" holds for the rows used, not for what the
    numbers mean. The floors are applied to whatever closes are supplied. With
    split- and dividend-adjusted closes, a past price has been rescaled by
    corporate actions that happened later, so the price floor and the dollar
    volume on a past date are not what a trader saw that day: the screen
    carries look-ahead. Pass unadjusted closes and volumes (see
    `screen_inputs`) to remove it.
    """
    window = rules.liquidity_window_days
    dollar_volume = close * volume
    median_dollar_volume = dollar_volume.rolling(window, min_periods=window).median()
    price_ok = close >= rules.min_price
    liquidity_ok = median_dollar_volume >= rules.min_median_dollar_volume
    return price_ok & liquidity_ok


def screen_inputs(panel: PricePanel) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Close and volume for the screen: unadjusted when the source supplied them.

    Returns still come from the adjusted closes; only the floors use these.
    """
    if panel.unadjusted_close is not None and panel.unadjusted_volume is not None:
        return panel.unadjusted_close, panel.unadjusted_volume
    return panel.close, panel.volume
