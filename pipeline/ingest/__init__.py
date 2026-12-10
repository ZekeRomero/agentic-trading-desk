"""Daily price bars, one adapter per vendor behind a single interface."""

from pipeline.ingest.base import PricePanel, PriceSource, to_panel, validate_bars
from pipeline.ingest.csv_source import CsvPriceSource
from pipeline.ingest.stooq_source import StooqPriceSource
from pipeline.ingest.synthetic import SYNTHETIC_BENCHMARK, SyntheticPriceSource
from pipeline.ingest.yfinance_source import YFinancePriceSource

__all__ = [
    "SYNTHETIC_BENCHMARK",
    "CsvPriceSource",
    "PricePanel",
    "PriceSource",
    "StooqPriceSource",
    "SyntheticPriceSource",
    "YFinancePriceSource",
    "to_panel",
    "validate_bars",
]
