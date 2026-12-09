"""The end-to-end loop and its report, including the honesty labels."""

from __future__ import annotations

import json

import pytest

from pipeline.backtest.engine import BacktestConfig
from pipeline.cli import main
from pipeline.ingest import SYNTHETIC_BENCHMARK, CsvPriceSource
from pipeline.report import SYNTHETIC_WARNING, render_text, run_research, write_report
from pipeline.universe import UniverseRules

CONFIG = BacktestConfig(top_n=5, rebalance_every=10)


@pytest.fixture(scope="module")
def report(source):
    rules = UniverseRules(min_price=5.0, min_median_dollar_volume=1e6, liquidity_window_days=20)
    return run_research(source, SYNTHETIC_BENCHMARK, rules, CONFIG, horizon=10, quantiles=3)


def test_report_is_flagged_synthetic_in_data_and_text(report) -> None:
    assert report["data"]["synthetic"] is True
    assert report["warnings"][0] == SYNTHETIC_WARNING
    text = render_text(report)
    assert text.count(SYNTHETIC_WARNING) == 2
    assert "Not investment advice." in text


def test_report_is_strict_json(report) -> None:
    encoded = json.dumps(report, allow_nan=False)
    assert json.loads(encoded) == report


def test_report_is_deterministic(report, source, rules) -> None:
    again = run_research(source, SYNTHETIC_BENCHMARK, rules, CONFIG, horizon=10, quantiles=3)
    assert again == report


def test_report_has_every_required_metric(report) -> None:
    backtest = report["backtest"]
    for side in ("portfolio", "benchmark"):
        assert set(backtest[side]) == {
            "total_return",
            "cagr",
            "annualised_volatility",
            "sharpe",
            "max_drawdown",
        }
    assert set(backtest["excess"]) == {"excess_total_return", "excess_cagr"}
    assert backtest["annual_turnover"] > 0
    for evaluation in report["factor_evaluation"].values():
        assert {"mean", "t_stat", "hit_rate", "periods"} <= set(evaluation["ic"])
        assert len(evaluation["mean_return_by_quantile"]) == 3


def test_benchmark_is_never_ranked_or_held(report) -> None:
    ranked = [row["ticker"] for row in report["ranking"]["top"]]
    assert ranked
    assert SYNTHETIC_BENCHMARK not in ranked
    assert report["data"]["tickers"] == 40


def test_ranking_is_sorted_best_first(report) -> None:
    scores = [row["score"] for row in report["ranking"]["top"]]
    assert scores == sorted(scores, reverse=True)


def test_unknown_benchmark_is_rejected(source, rules) -> None:
    with pytest.raises(ValueError, match="not in the price data"):
        run_research(source, "MISSING", rules, CONFIG)


def test_write_report_creates_both_files(report, tmp_path) -> None:
    json_path, text_path = write_report(report, tmp_path / "nested")
    assert json.loads(json_path.read_text()) == report
    assert text_path.read_text() == render_text(report)


def test_cli_runs_on_synthetic_data(tmp_path, capsys) -> None:
    assert main(["run", "--seed", "5", "--out-dir", str(tmp_path)]) == 0
    printed = capsys.readouterr().out
    assert "SYNTHETIC DATA" in printed
    assert json.loads((tmp_path / "report.json").read_text())["data"]["synthetic"] is True


def test_cli_runs_on_a_local_csv_without_the_synthetic_label(source, tmp_path, capsys) -> None:
    csv_path = tmp_path / "bars.csv"
    source.daily_bars().to_csv(csv_path, index=False)
    arguments = ["run", "--source", "csv", "--csv", str(csv_path), "--benchmark", "SYNMKT"]
    assert main([*arguments, "--top-n", "5", "--out-dir", str(tmp_path / "out")]) == 0
    printed = capsys.readouterr().out
    assert "SYNTHETIC DATA" not in printed
    assert "survivorship bias" in printed
    assert "Not investment advice." in printed


def test_csv_and_synthetic_paths_agree_on_the_numbers(source, rules, report, tmp_path) -> None:
    csv_path = tmp_path / "bars.csv"
    source.daily_bars().to_csv(csv_path, index=False)
    from_csv = run_research(CsvPriceSource(csv_path), SYNTHETIC_BENCHMARK, rules, CONFIG, 10, 3)
    assert from_csv["backtest"]["portfolio"] == pytest.approx(report["backtest"]["portfolio"])


def test_cli_csv_source_requires_a_path() -> None:
    with pytest.raises(SystemExit, match="--csv PATH is required"):
        main(["run", "--source", "csv"])


def test_cli_csv_defaults_to_spy_benchmark(source, tmp_path) -> None:
    csv_path = tmp_path / "bars.csv"
    source.daily_bars().to_csv(csv_path, index=False)
    with pytest.raises(ValueError, match="'SPY' is not in the price data"):
        main(["run", "--source", "csv", "--csv", str(csv_path), "--out-dir", str(tmp_path)])
