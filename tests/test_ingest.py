"""Adapters: canonical shape, validation at the boundary, deterministic synthetic data."""

from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd
import pytest

from pipeline.ingest import (
    SYNTHETIC_BENCHMARK,
    CsvPriceSource,
    SyntheticPriceSource,
    YFinancePriceSource,
    to_panel,
    validate_bars,
)
from pipeline.ingest.base import BAR_COLUMNS
from pipeline.ingest.yfinance_source import normalise_download


def bars(rows: list[tuple[str, str, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=list(BAR_COLUMNS))


def test_synthetic_same_seed_gives_identical_bars() -> None:
    first = SyntheticPriceSource(seed=3, n_tickers=5, n_days=30).daily_bars()
    second = SyntheticPriceSource(seed=3, n_tickers=5, n_days=30).daily_bars()
    pd.testing.assert_frame_equal(first, second)


def test_synthetic_different_seed_gives_different_bars() -> None:
    first = SyntheticPriceSource(seed=3, n_tickers=5, n_days=30).daily_bars()
    second = SyntheticPriceSource(seed=4, n_tickers=5, n_days=30).daily_bars()
    assert not np.allclose(first["close"], second["close"])


def test_synthetic_window_does_not_change_values() -> None:
    generator = SyntheticPriceSource(seed=3, n_tickers=5, n_days=60)
    full = generator.daily_bars()
    window = generator.daily_bars(start=date(2015, 2, 2), end=date(2015, 2, 27))
    expected = full[(full["date"] >= "2015-02-02") & (full["date"] <= "2015-02-27")]
    pd.testing.assert_frame_equal(window, expected.reset_index(drop=True))


def test_synthetic_is_labelled_and_uses_fake_tickers() -> None:
    generator = SyntheticPriceSource(seed=3, n_tickers=5, n_days=10)
    tickers = set(generator.daily_bars()["ticker"])
    assert generator.is_synthetic
    assert generator.name == "synthetic"
    assert tickers == {"SYN000", "SYN001", "SYN002", "SYN003", "SYN004", SYNTHETIC_BENCHMARK}


def test_synthetic_has_one_row_per_date_and_ticker() -> None:
    table = SyntheticPriceSource(seed=3, n_tickers=5, n_days=10).daily_bars()
    assert len(table) == 10 * 6
    assert list(table.columns) == [*BAR_COLUMNS, "delist_return"]
    assert table["delist_return"].isna().all()
    assert (table["close"] > 0).all()


def test_validate_rejects_missing_column() -> None:
    with pytest.raises(ValueError, match="missing columns"):
        validate_bars(pd.DataFrame({"date": ["2020-01-01"], "ticker": ["A"], "close": [1.0]}))


def test_validate_rejects_duplicate_rows() -> None:
    with pytest.raises(ValueError, match="same date and ticker"):
        validate_bars(bars([("2020-01-01", "A", 1.0, 10), ("2020-01-01", "A", 2.0, 10)]))


def test_validate_rejects_non_positive_close() -> None:
    with pytest.raises(ValueError, match="zero or negative"):
        validate_bars(bars([("2020-01-01", "A", 0.0, 10)]))


def test_validate_rejects_negative_volume() -> None:
    with pytest.raises(ValueError, match="negative volume"):
        validate_bars(bars([("2020-01-01", "A", 1.0, -1)]))


def test_validate_sorts_and_parses_dates() -> None:
    clean = validate_bars(bars([("2020-01-02", "B", 2.0, 5), ("2020-01-01", "A", 1.0, 5)]))
    assert list(clean["ticker"]) == ["A", "B"]
    assert clean["date"].iloc[0] == pd.Timestamp("2020-01-01")


def test_panel_leaves_missing_bars_as_nan() -> None:
    panel = to_panel(
        bars(
            [
                ("2020-01-01", "A", 1.0, 5),
                ("2020-01-01", "B", 2.0, 6),
                ("2020-01-02", "A", 1.5, 7),
            ]
        )
    )
    assert panel.close.shape == (2, 2)
    assert np.isnan(panel.close.loc["2020-01-02", "B"])
    assert panel.volume.loc["2020-01-02", "A"] == 7


def test_panel_without_drops_ticker_from_both_tables() -> None:
    panel = to_panel(bars([("2020-01-01", "A", 1.0, 5), ("2020-01-01", "B", 2.0, 6)]))
    trimmed = panel.without("B")
    assert list(trimmed.close.columns) == ["A"]
    assert list(trimmed.volume.columns) == ["A"]


def test_csv_round_trip_and_window(tmp_path) -> None:
    original = SyntheticPriceSource(seed=3, n_tickers=4, n_days=15).daily_bars()
    path = tmp_path / "bars.csv"
    original.to_csv(path, index=False)
    csv_source = CsvPriceSource(path)
    assert not csv_source.is_synthetic
    pd.testing.assert_frame_equal(csv_source.daily_bars(), original)
    windowed = csv_source.daily_bars(start=date(2015, 1, 12))
    assert windowed["date"].min() == pd.Timestamp("2015-01-12")


def test_csv_with_bad_rows_fails_at_load(tmp_path) -> None:
    path = tmp_path / "bars.csv"
    path.write_text("date,ticker,close,volume\n2020-01-01,A,-3,10\n")
    with pytest.raises(ValueError, match="zero or negative"):
        CsvPriceSource(path).daily_bars()


def download_table() -> pd.DataFrame:
    """A hand-made table in the (field, ticker) layout the yfinance adapter expects."""
    columns = pd.MultiIndex.from_product([["Close", "Volume"], ["AAA", "BBB"]])
    values = [[10.0, 20.0, 100.0, 200.0], [11.0, np.nan, 110.0, np.nan]]
    return pd.DataFrame(values, index=pd.to_datetime(["2020-01-02", "2020-01-03"]), columns=columns)


def test_yfinance_reshape_drops_days_without_a_close() -> None:
    table = normalise_download(download_table())
    assert list(table.columns) == list(BAR_COLUMNS)
    assert len(table) == 3
    row = table[(table["ticker"] == "BBB")].iloc[0]
    assert (row["close"], row["volume"]) == (20.0, 200.0)


def test_yfinance_reshape_rejects_flat_columns() -> None:
    with pytest.raises(ValueError, match="field, ticker"):
        normalise_download(pd.DataFrame({"Close": [1.0]}))


def test_yfinance_adapter_requests_adjusted_prices_from_injected_downloader() -> None:
    seen: dict[str, object] = {}

    def fake_download(**options: object) -> pd.DataFrame:
        seen.update(options)
        return download_table()

    adapter = YFinancePriceSource(["AAA", "BBB"], downloader=fake_download)
    table = adapter.daily_bars(end=date(2020, 1, 2))
    assert seen["auto_adjust"] is True
    assert seen["tickers"] == ["AAA", "BBB"]
    assert set(table["date"]) == {pd.Timestamp("2020-01-02")}


def test_yfinance_adapter_needs_tickers() -> None:
    with pytest.raises(ValueError, match="at least one ticker"):
        YFinancePriceSource([])


def test_yfinance_adapter_explains_missing_package(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "yfinance", None)
    with pytest.raises(RuntimeError, match="not installed"):
        YFinancePriceSource(["AAA"]).daily_bars()


@pytest.mark.parametrize("close", [np.inf, -np.inf, np.nan])
def test_validate_rejects_non_finite_close(close: float) -> None:
    with pytest.raises(ValueError, match="close that is not a finite number"):
        validate_bars(bars([("2020-01-01", "A", close, 10)]))


@pytest.mark.parametrize("volume", [np.inf, np.nan])
def test_validate_rejects_non_finite_volume(volume: float) -> None:
    with pytest.raises(ValueError, match="volume that is not a finite number"):
        validate_bars(bars([("2020-01-01", "A", 1.0, volume)]))


def test_csv_with_infinite_close_fails_at_load(tmp_path) -> None:
    path = tmp_path / "bars.csv"
    path.write_text("date,ticker,close,volume\n2020-01-01,A,inf,10\n")
    with pytest.raises(ValueError, match="not a finite number"):
        CsvPriceSource(path).daily_bars()
