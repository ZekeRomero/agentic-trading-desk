"""Run the research loop and render its results as JSON-ready data and plain text."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline.backtest.engine import BacktestConfig, benchmark_values, run_backtest
from pipeline.backtest.metrics import excess_summary, performance_summary, relative_summary
from pipeline.factors.cross_section import COMPOSITE, build_scores
from pipeline.factors.evaluate import evaluate_factor
from pipeline.ingest.base import PricePanel, PriceSource, to_panel
from pipeline.universe import UniverseRules, eligible_mask, screen_inputs

SYNTHETIC_WARNING = (
    "SYNTHETIC DATA: prices were produced by a random-number generator. These results show "
    "that the code runs. They are not evidence that any strategy works."
)
BACKTEST_CAVEATS = (
    "Not investment advice.",
    "A backtest is a simulation of the past, not a forecast.",
    "If the price file holds only stocks that still trade today, results are biased upwards "
    "(survivorship bias).",
    "Costs are a flat proportional charge; real fills, spreads, and market impact differ.",
    "Delisting returns are applied where the price file supplies them. A held stock that stops "
    "trading without one is carried at its last price and no delisting loss is booked, which "
    "also biases results upwards.",
    "IC t-statistics treat periods as independent and carry no multiple-testing adjustment; "
    "alpha and beta are reported without standard errors.",
    "Published factor returns have shrunk after publication; discount any result heavily.",
)


SCREEN_LOOK_AHEAD = (
    "The universe screen ran on adjusted closes, which rescale past prices using later "
    "corporate actions, so the floors carry look-ahead; supply unadjusted_close and "
    "unadjusted_volume to remove it."
)
SURVIVORSHIP_NOTE = (
    "Same backtest rerun with every delisted name removed from the data, as a source listing "
    "only today's survivors would. On SYNTHETIC data the gap shows the code path works; it "
    "is not a measurement of any market."
)


def _backtest(stocks: PricePanel, rules: UniverseRules, config: BacktestConfig):
    """Screen, score, and backtest one panel; shared by the main run and the survivorship check."""
    eligible = eligible_mask(*screen_inputs(stocks), rules)
    scores = build_scores(stocks.close, eligible)
    result = run_backtest(stocks.close, scores[COMPOSITE], config, stocks.delist_return)
    return eligible, scores, result


def _survivorship_check(
    stocks: PricePanel, rules: UniverseRules, config: BacktestConfig, with_delisted: float
) -> dict[str, Any] | None:
    """Total return with the delisted names versus without them, or None if none delisted."""
    if stocks.delist_return is None:
        return None
    delisted = [str(t) for t in stocks.delist_return.columns[stocks.delist_return.notna().any()]]
    if not delisted:
        return None
    _, _, survivors = _backtest(stocks.drop_tickers(delisted), rules, config)
    survivors_only = performance_summary(survivors.values)["total_return"]
    return {
        "delisted_names": len(delisted),
        "total_return_with_delisted": with_delisted,
        "total_return_survivors_only": survivors_only,
        "survivors_only_minus_with_delisted": survivors_only - with_delisted,
        "note": SURVIVORSHIP_NOTE,
    }


def run_research(
    source: PriceSource,
    benchmark: str,
    rules: UniverseRules,
    config: BacktestConfig,
    horizon: int = 21,
    quantiles: int = 5,
) -> dict[str, Any]:
    """Ingest, screen, score, evaluate, and backtest; return one JSON-ready report."""
    panel = to_panel(source.daily_bars())
    if benchmark not in panel.close.columns:
        raise ValueError(f"benchmark {benchmark!r} is not in the price data")
    benchmark_close = panel.close[benchmark]
    stocks = panel.without(benchmark)

    eligible, scores, result = _backtest(stocks, rules, config)
    evaluations = {
        name: evaluate_factor(
            score, stocks.close, horizon, quantiles, config.trade_lag, stocks.delist_return
        ).to_dict()
        for name, score in scores.items()
    }
    portfolio = performance_summary(result.values)
    unadjusted = stocks.unadjusted_close is not None
    delistings = stocks.delist_return is not None and bool(stocks.delist_return.notna().any().any())
    benchmark_series = benchmark_values(benchmark_close, result.values)
    latest = scores[COMPOSITE].iloc[-1].dropna().sort_values(ascending=False)

    report = {
        "data": {
            "source": source.name,
            "synthetic": source.is_synthetic,
            "first_date": _iso(stocks.close.index[0]),
            "last_date": _iso(stocks.close.index[-1]),
            "tickers": int(stocks.close.shape[1]),
            "eligible_on_last_date": int(eligible.iloc[-1].sum()),
            "benchmark": benchmark,
            "delisting_returns_supplied": delistings,
            "screen_uses_unadjusted_prices": unadjusted,
        },
        "warnings": ([SYNTHETIC_WARNING] if source.is_synthetic else [])
        + list(BACKTEST_CAVEATS)
        + ([] if unadjusted else [SCREEN_LOOK_AHEAD]),
        "universe_rules": vars(rules),
        "factor_evaluation": evaluations,
        "ranking": {
            "date": _iso(scores[COMPOSITE].index[-1]),
            "score": COMPOSITE,
            "top": [
                {"ticker": ticker, "score": float(score)}
                for ticker, score in latest.head(config.top_n).items()
            ],
        },
        "backtest": {
            "config": vars(config),
            "start_date": _iso(result.values.index[0]),
            "first_trade_date": _iso(result.first_trade_date),
            "last_date": _iso(result.values.index[-1]),
            "rebalances": int(len(result.turnover)),
            "turnover": {
                "annual_one_way_ex_initial_build": result.annual_turnover_one_way(),
                "annual_two_sided_incl_initial": result.annual_turnover_two_sided(),
            },
            "total_costs": float(result.costs.sum()),
            "portfolio": portfolio,
            "benchmark": performance_summary(benchmark_series),
            "excess": excess_summary(result.values, benchmark_series),
            "relative": relative_summary(result.values, benchmark_series),
        },
        "survivorship_check": _survivorship_check(stocks, rules, config, portfolio["total_return"]),
    }
    return _json_safe(report)


def _iso(timestamp: pd.Timestamp) -> str:
    """Dates as plain YYYY-MM-DD strings."""
    return timestamp.date().isoformat()


def _json_safe(node: Any) -> Any:
    """Replace NaN with None and stringify keys, so the output is strict JSON."""
    if isinstance(node, dict):
        return {str(key): _json_safe(value) for key, value in node.items()}
    if isinstance(node, list | tuple):
        return [_json_safe(value) for value in node]
    if isinstance(node, float) and math.isnan(node):
        return None
    return node


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.2f}%"


def _num(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def render_text(report: dict[str, Any]) -> str:
    """Plain-text version of the report; warnings come first so they cannot be missed."""
    data, backtest = report["data"], report["backtest"]
    lines = ["RESEARCH PIPELINE REPORT", "=" * 24, ""]
    lines += [f"!! {warning}" for warning in report["warnings"]]
    lines += [
        "",
        f"Data: {data['source']}, {data['tickers']} tickers, "
        f"{data['first_date']} to {data['last_date']}; benchmark {data['benchmark']}",
        f"Eligible after price and volume floor on last date: {data['eligible_on_last_date']}",
        "",
        "FACTOR EVALUATION (non-overlapping periods; the spread is a diagnostic, not a trade)",
    ]
    for name, evaluation in report["factor_evaluation"].items():
        ic = evaluation["ic"]
        by_quantile = "  ".join(
            f"Q{bucket}={_pct(value)}"
            for bucket, value in evaluation["mean_return_by_quantile"].items()
        )
        lines += [
            f"  {name} ({evaluation['horizon_days']}-day forward return, "
            f"{evaluation['lag_days']}-day lag)",
            f"    rank IC: mean={_num(ic['mean'])} t={_num(ic['t_stat'])} "
            f"hit rate={_pct(ic['hit_rate'])} periods={ic['periods']}",
            f"    mean return by quantile: {by_quantile}",
            f"    top minus bottom={_pct(evaluation['top_minus_bottom'])}  "
            f"top-quantile turnover={_pct(evaluation['top_quantile_turnover'])}  "
            f"rank autocorrelation={_num(evaluation['rank_autocorrelation'])}",
        ]
    ranking = report["ranking"]
    lines += ["", f"RANKED LIST ({ranking['score']} score on {ranking['date']})"]
    lines += [
        f"  {place:>2}. {row['ticker']:<8} {row['score']:+.3f}"
        for place, row in enumerate(ranking["top"], start=1)
    ]
    config = backtest["config"]
    turnover, relative = backtest["turnover"], backtest["relative"]
    lines += [
        "",
        f"BACKTEST (long-only top {config['top_n']}, rebalance every "
        f"{config['rebalance_every']} days, trade {config['trade_lag']} day(s) after the signal, "
        f"{config['cost_bps']} bps per dollar traded)",
        f"  {backtest['start_date']} to {backtest['last_date']} (both series start at 1.0 before "
        f"any cost; first trade {backtest['first_trade_date']}), "
        f"{backtest['rebalances']} rebalances",
        f"  Turnover: {_num(turnover['annual_one_way_ex_initial_build'])}x one-way annual "
        "turnover, excluding the initial build",
        f"            {_num(turnover['annual_two_sided_incl_initial'])}x two-sided annual "
        "turnover, including the initial build (buys plus sells; what costs are charged on)",
        f"  Total costs: {_pct(backtest['total_costs'])} of the starting stake",
        f"  {'':<24}{'portfolio':>12}{'benchmark':>12}",
    ]
    labels = {
        "total_return": "Total return",
        "cagr": "CAGR",
        "annualised_volatility": "Annualised volatility",
        "max_drawdown": "Max drawdown",
    }
    lines += [
        f"  {label:<24}{_pct(backtest['portfolio'][key]):>12}{_pct(backtest['benchmark'][key]):>12}"
        for key, label in labels.items()
    ]
    lines += [
        f"  {'Sharpe (rf = 0)':<24}{_num(backtest['portfolio']['sharpe']):>12}"
        f"{_num(backtest['benchmark']['sharpe']):>12}",
        f"  Excess CAGR vs benchmark: {_pct(backtest['excess']['excess_cagr'])}; "
        f"excess total return: {_pct(backtest['excess']['excess_total_return'])}",
        "  Against the benchmark (regression of daily portfolio returns on benchmark returns, "
        "rf = 0):",
        f"    Beta {_num(relative['beta'])}   Alpha (annualised) "
        f"{_pct(relative['alpha_annualised'])}   Tracking error "
        f"{_pct(relative['tracking_error'])}   Information ratio "
        f"{_num(relative['information_ratio'])}",
    ]
    check = report.get("survivorship_check")
    if check:
        lines += [
            "",
            f"SURVIVORSHIP CHECK ({check['delisted_names']} delisted names)",
            f"  Total return with delisted names: {_pct(check['total_return_with_delisted'])}; "
            f"survivors only: {_pct(check['total_return_survivors_only'])}",
            f"  {check['note']}",
        ]
    if data["synthetic"]:
        lines += ["", f"!! {SYNTHETIC_WARNING}"]
    return "\n".join(lines) + "\n"


def write_report(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    """Write `report.json` and `report.txt` into `out_dir`, creating it if needed."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path, text_path = out_dir / "report.json", out_dir / "report.txt"
    json_path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    text_path.write_text(render_text(report))
    return json_path, text_path
