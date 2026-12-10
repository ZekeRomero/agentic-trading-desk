"""Stooq-format adapter, tested only against made-up fixture files; no network is used."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pandas as pd
import pytest

from pipeline.cli import main
from pipeline.ingest.stooq_source import (
    StooqError,
    StooqPriceSource,
    parse_stooq_csv,
    stooq_symbol,
    stooq_url,
)

FIXTURES = Path(__file__).parent / "fixtures" / "stooq"


def fixture_text(symbol: str) -> str:
    return (FIXTURES / f"{symbol}.csv").read_text()


class FakeFetcher:
    """Serves fixture files by symbol and records every URL asked for."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, url: str) -> str:
        self.urls.append(url)
        symbol = parse_qs(urlsplit(url).query)["s"][0]
        return fixture_text(symbol)


def test_symbol_is_lower_case_with_the_us_suffix() -> None:
    assert stooq_symbol("AAA") == "aaa.us"
    assert stooq_symbol("brk-b") == "brk-b.us"


@pytest.mark.parametrize("ticker", ["", "../etc", "A B", "A&apikey=x", "TOOLONGTICKER"])
def test_unsafe_tickers_are_rejected(ticker: str) -> None:
    with pytest.raises(ValueError, match="ticker"):
        stooq_symbol(ticker)


def test_url_asks_for_daily_bars_and_carries_the_key_only_when_given() -> None:
    query = parse_qs(urlsplit(stooq_url("aaa.us", None)).query)
    assert query == {"s": ["aaa.us"], "i": ["d"]}
    keyed = parse_qs(urlsplit(stooq_url("aaa.us", "k123")).query)
    assert keyed["apikey"] == ["k123"]


def test_parse_maps_close_and_volume_to_canonical_bars() -> None:
    bars = parse_stooq_csv(fixture_text("aaa.us"), "AAA")
    assert list(bars.columns) == ["date", "ticker", "close", "volume"]
    assert list(bars["close"]) == [10.20, 10.10, 10.80]
    assert list(bars["volume"]) == [120000.0, 98000.0, 150000.0]
    assert set(bars["ticker"]) == {"AAA"}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "empty"),
        ("No data", "no data"),
        ("Exceeded the daily hits limit", "daily limit"),
        ("Date,Close\n2024-01-02,1.0\n", "header"),
        ("Date,Open,High,Low,Close,Volume\n", "no rows"),
        ("Date,Open,High,Low,Close,Volume\n02/01/2024,1,1,1,1,1\n", "date"),
        ("Date,Open,High,Low,Close,Volume\n2024-01-02,1,1,1,-1,1\n", "positive"),
        ("Date,Open,High,Low,Close,Volume\n2024-01-02,1,1,1,1,-5\n", "volume"),
        ("Date,Open,High,Low,Close,Volume\n2024-01-02,1,0.5,1,1,1\n", "high"),
        ("Date,Open,High,Low,Close,Volume\n2024-01-02,1,2,1.5,1,1\n", "low"),
        ("Date,Open,High,Low,Close,Volume\n2024-01-02,1,1,1,abc,1\n", "number"),
        (
            "Date,Open,High,Low,Close,Volume\n2024-01-03,1,1,1,1,1\n2024-01-02,1,1,1,1,1\n",
            "increasing",
        ),
    ],
)
def test_parse_rejects_anything_unexpected(text: str, message: str) -> None:
    with pytest.raises(StooqError, match=message):
        parse_stooq_csv(text, "AAA")


def test_error_messages_never_contain_the_api_key(tmp_path: Path) -> None:
    source = StooqPriceSource(
        ["AAA"], cache_dir=tmp_path, fetcher=lambda url: "No data", api_key="secret-key"
    )
    with pytest.raises(StooqError) as raised:
        source.daily_bars()
    assert "secret-key" not in str(raised.value)


def test_bars_are_fetched_once_then_served_from_the_cache(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    first = StooqPriceSource(["AAA", "BBB"], cache_dir=tmp_path, fetcher=fetcher).daily_bars()
    second = StooqPriceSource(["AAA", "BBB"], cache_dir=tmp_path, fetcher=fetcher).daily_bars()
    assert len(fetcher.urls) == 2
    pd.testing.assert_frame_equal(first, second)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["aaa.us.csv", "bbb.us.csv"]


def test_refresh_fetches_again(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    StooqPriceSource(["AAA"], cache_dir=tmp_path, fetcher=fetcher).daily_bars()
    StooqPriceSource(["AAA"], cache_dir=tmp_path, fetcher=fetcher, refresh=True).daily_bars()
    assert len(fetcher.urls) == 2


def test_invalid_download_is_never_cached(tmp_path: Path) -> None:
    source = StooqPriceSource(["AAA"], cache_dir=tmp_path, fetcher=lambda url: "No data")
    with pytest.raises(StooqError):
        source.daily_bars()
    assert list(tmp_path.iterdir()) == []


def test_cache_never_stores_the_api_key(tmp_path: Path) -> None:
    StooqPriceSource(
        ["AAA"], cache_dir=tmp_path, fetcher=FakeFetcher(), api_key="secret-key"
    ).daily_bars()
    assert "secret-key" not in (tmp_path / "aaa.us.csv").read_text()


def test_window_is_applied_after_loading(tmp_path: Path) -> None:
    source = StooqPriceSource(["AAA"], cache_dir=tmp_path, fetcher=FakeFetcher())
    bars = source.daily_bars(start=date(2024, 1, 3), end=date(2024, 1, 3))
    assert list(bars["close"]) == [10.10]


def test_source_is_labelled_real_not_synthetic() -> None:
    source = StooqPriceSource(["AAA"], fetcher=FakeFetcher())
    assert source.name == "stooq"
    assert not source.is_synthetic


def test_fetch_command_writes_a_bars_file_from_the_cache(tmp_path: Path, capsys) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    for name in ("aaa.us.csv", "bbb.us.csv"):
        shutil.copy(FIXTURES / name, cache / name)
    out = tmp_path / "bars.csv"
    arguments = ["fetch", "--tickers", "AAA", "BBB", "--cache-dir", str(cache), "--out", str(out)]
    assert main(arguments) == 0
    written = pd.read_csv(out)
    assert list(written.columns) == ["date", "ticker", "close", "volume"]
    assert len(written) == 6
    assert "never been run against the live service" in capsys.readouterr().out
