"""Command line entry: `uv run python -m pipeline run ...`."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from pipeline.backtest.engine import BacktestConfig
from pipeline.ingest import (
    SYNTHETIC_BENCHMARK,
    CsvPriceSource,
    PriceSource,
    StooqPriceSource,
    SyntheticPriceSource,
)
from pipeline.ingest.stooq_source import DEFAULT_CACHE_DIR
from pipeline.report import render_text, run_research, write_report
from pipeline.universe import DEFAULT_UNIVERSE_PATH, load_universe_rules

DEFAULT_OUT_DIR = Path("data/reports")
DEFAULT_FETCH_OUT = Path("data/prices/stooq_bars.csv")
UNTESTED_LIVE_NOTE = (
    "Note: the Stooq adapter has never been run against the live service; it is tested only "
    "against made-up fixture files. Check the data before trusting it."
)


def build_parser() -> argparse.ArgumentParser:
    """Define the arguments; defaults mirror `BacktestConfig` so there is one set of defaults."""
    defaults = BacktestConfig()
    parser = argparse.ArgumentParser(
        prog="python -m pipeline",
        description="Screen, score, evaluate, and backtest on synthetic, CSV, or Stooq prices.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the whole research loop and write a report")
    run.add_argument("--source", choices=["synthetic", "csv", "stooq"], default="synthetic")
    run.add_argument("--csv", type=Path, help="bars file (date,ticker,close,volume) for csv")
    run.add_argument("--tickers", nargs="+", help="tickers for stooq, benchmark included")
    run.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    run.add_argument("--seed", type=int, default=7, help="seed for the synthetic generator")
    run.add_argument("--benchmark", help="benchmark ticker; default SPY for csv")
    run.add_argument("--universe-config", type=Path, default=DEFAULT_UNIVERSE_PATH)
    run.add_argument("--top-n", type=int, default=defaults.top_n)
    run.add_argument("--rebalance-days", type=int, default=defaults.rebalance_every)
    run.add_argument("--cost-bps", type=float, default=defaults.cost_bps)
    run.add_argument("--horizon", type=int, default=21, help="forward-return days for evaluation")
    run.add_argument("--quantiles", type=int, default=5)
    run.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)

    fetch = commands.add_parser(
        "fetch", help="download daily bars from Stooq into the cache and write one bars CSV"
    )
    fetch.add_argument("--tickers", nargs="+", required=True)
    fetch.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    fetch.add_argument("--out", type=Path, default=DEFAULT_FETCH_OUT)
    fetch.add_argument("--refresh", action="store_true", help="ignore the cache and fetch again")
    return parser


def select_source(args: argparse.Namespace) -> tuple[PriceSource, str]:
    """Pick the adapter and the benchmark ticker that goes with it."""
    if args.source == "csv":
        if args.csv is None:
            raise SystemExit("--csv PATH is required with --source csv")
        return CsvPriceSource(args.csv), args.benchmark or "SPY"
    if args.source == "stooq":
        if not args.tickers:
            raise SystemExit("--tickers is required with --source stooq")
        benchmark = args.benchmark or "SPY"
        tickers = list(dict.fromkeys([*args.tickers, benchmark]))
        return StooqPriceSource(tickers, cache_dir=args.cache_dir), benchmark
    return SyntheticPriceSource(seed=args.seed), args.benchmark or SYNTHETIC_BENCHMARK


def main(argv: Sequence[str] | None = None) -> int:
    """Run the chosen command."""
    args = build_parser().parse_args(argv)
    if args.command == "fetch":
        return fetch(args)
    return run(args)


def fetch(args: argparse.Namespace) -> int:
    """Fill the cache and write the combined bars as one CSV for `run --source csv`."""
    source = StooqPriceSource(args.tickers, cache_dir=args.cache_dir, refresh=args.refresh)
    bars = source.daily_bars()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    bars.to_csv(args.out, index=False, date_format="%Y-%m-%d")
    print(f"Wrote {len(bars)} bars for {bars['ticker'].nunique()} tickers to {args.out}")
    print(UNTESTED_LIVE_NOTE)
    return 0


def run(args: argparse.Namespace) -> int:
    """Run the loop, print the text report, and save both report files."""
    source, benchmark = select_source(args)
    config = BacktestConfig(
        top_n=args.top_n, rebalance_every=args.rebalance_days, cost_bps=args.cost_bps
    )
    rules = load_universe_rules(args.universe_config)
    report = run_research(source, benchmark, rules, config, args.horizon, args.quantiles)
    print(render_text(report), end="")
    json_path, text_path = write_report(report, args.out_dir)
    print(f"\nWrote {json_path} and {text_path}")
    return 0
