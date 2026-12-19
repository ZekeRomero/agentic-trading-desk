# Trading Desk

[![ci](https://github.com/ZekeRomero/agentic-trading-desk/actions/workflows/ci.yml/badge.svg)](https://github.com/ZekeRomero/agentic-trading-desk/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

An equity factor research pipeline in plain Python (pandas and numpy, no model
calls). One command loads daily prices, applies a price and liquidity screen,
builds point-in-time factors, evaluates them, and runs a delisting-aware,
long-only backtest against a benchmark. The tests check that no step can see
the future.

It is the research layer of a planned agent-run trading desk. The agents are
not built yet; see [Status](#status).

## Try it

Needs [uv](https://docs.astral.sh/uv/). No API keys and no network after
install.

```bash
git clone https://github.com/ZekeRomero/agentic-trading-desk && cd agentic-trading-desk
uv sync
uv run python -m pipeline run
```

This runs the whole loop in a couple of seconds on seeded synthetic prices: 200
tickers from 2015 to 2019, 20 of which delist along the way. It prints the
report and writes `report.txt` and `report.json` to `data/reports/`. Abridged
output with the default seed:

```text
!! SYNTHETIC DATA: prices were produced by a random-number generator. These results show that the code runs. They are not evidence that any strategy works.
...
Data: synthetic, 200 tickers, 2015-01-02 to 2019-10-31; benchmark SYNMKT
Eligible after price and volume floor on last date: 63

FACTOR EVALUATION (non-overlapping periods; the spread is a diagnostic, not a trade)
  momentum_12_1 (21-day forward return, 1-day lag)
    rank IC: mean=-0.001 t=-0.038 hit rate=59.57% periods=47
...
BACKTEST (long-only top 10, rebalance every 21 days, trade 1 day(s) after the signal, 10.0 bps per dollar traded)
...
                             portfolio   benchmark
  Total return                 -16.69%     -19.49%
  Max drawdown                 -38.50%     -39.39%
  Sharpe (rf = 0)               -0.217      -0.284
    Beta 0.839   Alpha (annualised) 0.24%   Tracking error 9.52%   Information ratio 0.100

SURVIVORSHIP CHECK (20 delisted names)
  Total return with delisted names: -16.69%; survivors only: -11.44%
```

The prices are random numbers, so the figures show that the code runs and
nothing about any market. The survivorship check is the point of the last
block: dropping the names that delisted, as a price source holding only
today's survivors would, makes the same strategy look better.

## What it does

`ingest → universe screen → factors → cross-sectional scores → factor evaluation → backtest → report`

- **Ingest.** Daily bars (`date, ticker, close, volume`) from a CSV file or a
  seeded synthetic generator, validated at the boundary. Optional columns:
  `delist_return` on a stock's last bar, and `unadjusted_close` with
  `unadjusted_volume` for the screen.
- **Universe screen.** Minimum price and minimum median dollar volume, applied
  before any factor is scored. It uses unadjusted prices when the source
  supplies them, because adjusted closes rescale the past using later
  corporate actions. The report warns when it had to fall back to adjusted
  closes.
- **Factors.** 12-1 momentum and low volatility. The value on date t uses
  closes up to t only. Each is z-scored across the eligible stocks on each
  date and averaged into a composite.
- **Evaluation.** Rank information coefficient with its t-statistic, mean
  forward return by quantile, and turnover, on non-overlapping periods.
- **Backtest.** Daily close-to-close simulation of an equal-weight, long-only
  top-N portfolio. Trades lag the signal and pay a proportional cost. Reported
  against a benchmark: return, CAGR, volatility, drawdown, Sharpe, turnover,
  beta, alpha, tracking error, and information ratio.
- **Delistings.** A delisting return is booked the day after a stock's last
  bar, in both the backtest and the factor evaluation, and the report reruns
  the backtest without the delisted names to show the survivorship effect.

Scope, design choices, and known limits are in
[`docs/research-pipeline-spec.md`](docs/research-pipeline-spec.md). Read the
limits before trusting any number.

## Tests

```bash
uv run pytest            # 207 tests, about 4 seconds, no network
uv run ruff check && uv run ruff format --check
```

The look-ahead tests change the data after a cut-off date and rerun the
pipeline; nothing before the cut-off may move. They cover the universe mask,
each factor, the composite scores, and the backtest's weights and portfolio
values, with and without delistings. A positive control feeds the evaluator a
factor built from future returns and checks that it scores a perfect IC, so a
broken evaluator cannot hide a leak.

CI runs the tests, ruff, and a gitleaks scan of the full history on every push.

## Your own prices

```bash
uv run python -m pipeline run --source csv --csv bars.csv --benchmark SPY
```

The CSV needs the columns `date,ticker,close,volume` with split- and
dividend-adjusted closes, and must include the benchmark ticker. `uv run python
-m pipeline run --help` lists the other options (top N, rebalance interval,
costs, horizon, quantiles).

There is also a Stooq adapter with an on-disk cache (`pipeline fetch`,
`--source stooq`). It is tested only against made-up fixture files; it has
never been run against the live Stooq service, and whether Stooq's closes are
adjusted is unverified. Read Stooq's terms before using it. A yfinance adapter
(`uv sync --extra yfinance`) is likewise untested against the live service.

## Layout

```
pipeline/
  ingest/      PriceSource interface; CSV, synthetic, Stooq, yfinance adapters
  universe.py  price and dollar-volume screen
  factors/     momentum, low volatility, cross-sectional scores, evaluation
  backtest/    engine and performance metrics
  delisting.py delisting returns
  report.py    text and JSON report
  cli.py       `python -m pipeline run` and `fetch`
config/        universe.yaml (screen thresholds), brokerage read allowlist
tests/         unit, look-ahead, and end-to-end report tests
docs/          pipeline spec and the agent desk design
```

## Status

Built: the research pipeline above, and a default-deny guard for brokerage
tools (`.claude/hooks/robinhood_guard.py`), which blocks every tool not on a
read allowlist and logs each call.

Not built: the agents, the order gate, any trading, live data feeds, the
database, and the dashboard. No result from real market data exists yet. The
plan for the agent desk (nightly scans, a shortlist, research and skeptic
agents, a risk manager, and an order gate written in code) is in
[`docs/agent-desk-design.md`](docs/agent-desk-design.md). The house rules for
Claude Code sessions in this repository are in `.claude/CLAUDE.md`.

Not investment advice. This is a personal engineering project.

## License

MIT
