"""Stooq adapter: free daily bars, one CSV per symbol, cached on disk.

NEVER RUN AGAINST THE LIVE SERVICE. No network is reachable where this was
written. The parsing, validation, caching, and URL building are unit-tested
against made-up fixture files in the layout Stooq is publicly described as
returning; the HTTP call in `default_fetcher` has never been executed.

What the public descriptions say, and what is unverified:
  * Endpoint `https://stooq.com/q/d/l/?s=<symbol>&i=d`; US symbols take the
    `.us` suffix; the body is CSV with the header
    `Date,Open,High,Low,Close,Volume` and ISO dates.
  * Third-party descriptions state that an API key, obtained through a form on
    the site, has been required since early 2026, that there is a daily
    request quota whose breach returns a "daily hits limit" message, and that
    the data is free for non-commercial use. None of this was checked against
    Stooq's own terms; read them before use. The key, if any, comes from the
    `STOOQ_API_KEY` environment variable (kept in the gitignored `.env`); it
    is never written to the cache or put in an error message.
  * Whether `Close` is adjusted for splits and dividends is not stated in any
    public documentation found. This adapter passes it through as `close`.
    Check it against a known split before trusting any return computed from
    it.
  * Like other free sources, it is not known to keep history for delisted
    stocks, so results on it carry survivorship bias and no delisting returns.

Only a download that passes every check is cached, so a cached file is
always a valid one. Delete the cache, or use `refresh`, to fetch again.
"""

from __future__ import annotations

import io
import os
import re
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import pandas as pd

from pipeline.ingest.base import clip_dates, validate_bars

STOOQ_URL = "https://stooq.com/q/d/l/"
STOOQ_HEADER: tuple[str, ...] = ("Date", "Open", "High", "Low", "Close", "Volume")
DEFAULT_CACHE_DIR = Path("data/cache/stooq")
API_KEY_ENV = "STOOQ_API_KEY"
_TICKER = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,9}$")
_KNOWN_ERRORS = {
    "no data": "Stooq returned no data for this symbol",
    "exceeded the daily hits limit": "Stooq refused the request: daily limit reached",
}

Fetcher = Callable[[str], str]


class StooqError(ValueError):
    """A download that is not a clean daily-bar CSV."""


def stooq_symbol(ticker: str) -> str:
    """US ticker -> Stooq symbol, e.g. AAPL -> aapl.us.

    Only letters, digits, and hyphens are accepted, so a ticker can never
    inject anything into the URL or the cache path.
    """
    if not _TICKER.match(ticker):
        raise ValueError(f"ticker {ticker!r} is not a plain US ticker")
    return f"{ticker.lower()}.us"


def stooq_url(symbol: str, api_key: str | None) -> str:
    """Full daily history for one symbol; the date window is applied locally."""
    query = {"s": symbol, "i": "d"}
    if api_key:
        query["apikey"] = api_key
    return f"{STOOQ_URL}?{urlencode(query)}"


def default_fetcher(url: str) -> str:
    """Plain HTTPS GET with the standard library. UNTESTED: never run against the service."""
    request = urllib.request.Request(url, headers={"User-Agent": "research-pipeline"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def parse_stooq_csv(text: str, ticker: str) -> pd.DataFrame:
    """Strictly parse one symbol's CSV into canonical bars, or raise `StooqError`."""
    body = text.lstrip("﻿").strip()
    if not body:
        raise StooqError(f"{ticker}: the response was empty")
    first_line = body.splitlines()[0].strip()
    for marker, message in _KNOWN_ERRORS.items():
        if first_line.lower().startswith(marker):
            raise StooqError(f"{ticker}: {message}")
    if tuple(part.strip() for part in first_line.split(",")) != STOOQ_HEADER:
        raise StooqError(f"{ticker}: unexpected header; expected {','.join(STOOQ_HEADER)}")
    table = pd.read_csv(io.StringIO(body), dtype=str)
    if table.empty:
        raise StooqError(f"{ticker}: the file has a header but no rows")
    try:
        dates = pd.to_datetime(table["Date"], format="%Y-%m-%d")
    except ValueError as error:
        raise StooqError(f"{ticker}: a date is not in YYYY-MM-DD form") from error
    try:
        numbers = table[list(STOOQ_HEADER[1:])].apply(pd.to_numeric).astype(float)
    except ValueError as error:
        raise StooqError(f"{ticker}: a price or volume is not a number") from error
    if not np.isfinite(numbers.to_numpy()).all():
        raise StooqError(f"{ticker}: a price or volume is missing or not a finite number")
    if not dates.is_monotonic_increasing or dates.duplicated().any():
        raise StooqError(f"{ticker}: dates are not strictly increasing")
    prices = numbers[["Open", "High", "Low", "Close"]]
    if (prices <= 0).any().any():
        raise StooqError(f"{ticker}: every price must be positive")
    if (numbers["Volume"] < 0).any():
        raise StooqError(f"{ticker}: a volume is negative")
    if (numbers["High"] < prices.max(axis=1)).any():
        raise StooqError(f"{ticker}: a high is below the open, low, or close")
    if (numbers["Low"] > prices.min(axis=1)).any():
        raise StooqError(f"{ticker}: a low is above the open, high, or close")
    bars = pd.DataFrame(
        {"date": dates, "ticker": ticker, "close": numbers["Close"], "volume": numbers["Volume"]}
    )
    return validate_bars(bars)


@dataclass
class StooqPriceSource:
    """Daily bars for an explicit ticker list, fetched once and then read from the cache."""

    tickers: Sequence[str]
    cache_dir: Path = DEFAULT_CACHE_DIR
    fetcher: Fetcher | None = None
    api_key: str | None = field(default=None, repr=False)
    refresh: bool = False
    name: str = "stooq"
    is_synthetic: bool = False

    def __post_init__(self) -> None:
        if not self.tickers:
            raise ValueError("at least one ticker is required")
        self.tickers = [ticker.upper() for ticker in self.tickers]
        for ticker in self.tickers:
            stooq_symbol(ticker)

    def daily_bars(self, start: date | None = None, end: date | None = None) -> pd.DataFrame:
        """Load every ticker (cache first), validate, combine, and window."""
        frames = [self._load(ticker) for ticker in self.tickers]
        return clip_dates(validate_bars(pd.concat(frames, ignore_index=True)), start, end)

    def _load(self, ticker: str) -> pd.DataFrame:
        symbol = stooq_symbol(ticker)
        path = Path(self.cache_dir) / f"{symbol}.csv"
        if path.exists() and not self.refresh:
            return parse_stooq_csv(path.read_text(), ticker)
        fetch = self.fetcher or default_fetcher
        api_key = self.api_key if self.api_key is not None else os.environ.get(API_KEY_ENV)
        text = fetch(stooq_url(symbol, api_key))
        bars = parse_stooq_csv(text, ticker)
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".csv.partial")
        partial.write_text(text)
        partial.replace(path)
        return bars
