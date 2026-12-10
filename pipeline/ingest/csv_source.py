"""Local-file adapter: bars the owner already has on disk."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from pipeline.ingest.base import clip_dates, validate_bars


@dataclass(frozen=True)
class CsvPriceSource:
    """Reads one long CSV with the columns date, ticker, close, volume.

    The file's `close` must be split- and dividend-adjusted; this adapter cannot
    tell and does not adjust anything. Optional columns: `delist_return` on a
    stock's final bar, and `unadjusted_close` with `unadjusted_volume` for the
    universe screen (see `pipeline.ingest.base`).
    """

    path: Path
    name: str = "csv"
    is_synthetic: bool = False

    def daily_bars(self, start: date | None = None, end: date | None = None) -> pd.DataFrame:
        """Load, validate, and window the file."""
        bars = validate_bars(pd.read_csv(self.path))
        return clip_dates(bars, start, end)
