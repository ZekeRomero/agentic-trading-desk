# Trading Desk

**What exists today:** a deterministic research pipeline for US stocks, in
plain Python with no model calls. One command loads daily prices, applies a
price and liquidity floor, scores stocks on two price factors, evaluates the
factors, and runs a long-only backtest against a benchmark. It runs on
synthetic or local-file prices and has never been run on real market data. A
free-source (Stooq) price adapter exists but has never been run against the
live service.

**What it is being built towards:** a local, multi-agent research and trading
desk on Claude Code. That desk is the design target, not a working system. No
agent, no trading, no live data feed, no database, and no dashboard exist yet.

> **Status: early build.** Built: the brokerage safety guard, the design
> document, and the first slice of the research pipeline (price adapters, the
> universe floor, two price factors, factor evaluation, and a long-only
> backtest with benchmark statistics). Not built: everything under "Design
> target" below, including the order gate, so no order can be placed.

> **Not investment advice.** This is a personal engineering project. Published
> research finds most LLM trading agents do not beat holding an index fund.
> Run it only with money you can afford to lose entirely.

## What runs today: the research pipeline

`ingest → universe floor → factors → cross-sectional scores → factor evaluation → backtest → report`

- **Ingest.** Daily bars (`date, ticker, close, volume`) from a CSV file, a
  seeded synthetic generator, or a cached Stooq download, validated at the
  boundary. Optional columns: `delist_return` on a stock's last bar, and
  `unadjusted_close` with `unadjusted_volume` for the screen.
- **Delistings.** Where supplied, a delisting return is booked the day after a
  stock's last bar in both the backtest and the factor evaluation, and the
  report reruns the backtest without the delisted names to show the
  survivorship effect.
- **Universe floor.** Minimum price and minimum median dollar volume, on
  unadjusted prices when the source supplies them.
- **Factors.** 12-1 momentum and low volatility, z-scored across the eligible
  stocks on each date and averaged into a composite.
- **Evaluation.** Rank information coefficient, mean forward return by
  quantile, and turnover, on non-overlapping periods.
- **Backtest.** A daily close-to-close simulation of an equal-weight, long-only
  top-N portfolio with lagged trades and proportional costs, reported against a
  benchmark: return, volatility, drawdown, turnover, beta, alpha, tracking
  error, and information ratio.

The tests include look-ahead checks. Scope, choices, and known limits are in
`docs/research-pipeline-spec.md`; read the limits before trusting any number.

## Design target: the agent desk (not built)

None of the steps below runs today. They describe the intended design.

1. **Scan (scripts).** Nightly jobs would pull prices, SEC filings, and news
   for the whole US market and score every liquid stock with documented
   factors.
2. **Shortlist (scripts).** Screens would cut thousands of tickers to a few
   dozen worth an agent's attention, plus anything already held.
3. **Evidence (agents, in parallel).** A news researcher and a fundamental
   analyst would each score the shortlist separately, with sourced facts.
4. **Thesis and challenge.** The portfolio manager would draft a proposal; a
   skeptic would try to break it.
5. **Risk.** The risk manager would size the position from the account's
   bankroll and the distance to the invalidation level, and could resize or
   veto.
6. **Execute.** One execution agent would place approved orders through a code
   gate.
7. **Grade.** Scripts would mark every past call to market and feed the results
   back into each agent's lesson file.

Every trade is meant to have a written analysis that can be opened from the
dashboard. Design detail:
`Local Agentic Trading Research Team — Plan & Implementation.md`.

## Safety model

The first two points are in force today; the rest are design rules for the desk.

- Brokerage tools are default-deny: `.claude/hooks/robinhood_guard.py` blocks
  every tool not on a read allowlist, and logs every call. This exists now.
- No account numbers, balances, keys, or trade history are stored in this
  repository. They live in gitignored local files.
- By design, agents will be able to read brokerage data and place stock orders
  that pass the order gate. The gate is not built, so every order tool is
  blocked. Agents can never deposit, withdraw, or transfer money.
- Only money placed in the broker's dedicated agent account can be traded.
- A pause switch stops all new orders; a drawdown limit trips it automatically.
  Neither is built yet.

## Requirements

For the research pipeline: Python 3.12 and [uv](https://docs.astral.sh/uv/).

For the agent desk, once built:

- macOS (a machine that stays on, e.g. a Mac mini, as the host)
- [Claude Code](https://code.claude.com) with a paid plan
- Free API keys: FRED, Alpaca, Finnhub
- Optional: a Robinhood account with its agent connection, Tailscale for
  viewing the dashboard from another machine

## Setup

What runs today:

```bash
git clone <this repo> && cd <repo>
uv sync
uv run pytest
uv run python -m pipeline run        # whole research loop on SYNTHETIC prices
uv run python -m pipeline run --source csv --csv bars.csv --benchmark SPY
# Stooq: NEVER RUN against the live service; tested only on made-up fixtures.
# Read Stooq's terms first; an API key, if needed, goes in STOOQ_API_KEY.
uv run python -m pipeline fetch --tickers AAPL MSFT SPY   # cache + data/prices/stooq_bars.csv
```

The run prints a report and writes `report.txt` and `report.json` to
`data/reports/` (gitignored). A CSV needs the columns `date,ticker,close,volume`
with split- and dividend-adjusted closes, and must include the benchmark ticker.

Sample output, abridged, from `uv run python -m pipeline run` (default seed).
**These prices are SYNTHETIC random numbers; the figures show the code runs
and say nothing about any market or strategy.**

```text
!! SYNTHETIC DATA: prices were produced by a random-number generator. These results show that the code runs. They are not evidence that any strategy works.
!! Not investment advice.
...
Data: synthetic, 200 tickers, 2015-01-02 to 2019-10-31; benchmark SYNMKT
Eligible after price and volume floor on last date: 63
...
  composite (21-day forward return, 1-day lag)
    rank IC: mean=-0.008 t=-0.399 hit rate=44.68% periods=47
...
                             portfolio   benchmark
  Total return                 -16.69%     -19.49%
  Sharpe (rf = 0)               -0.217      -0.284
...
SURVIVORSHIP CHECK (20 delisted names)
  Total return with delisted names: -16.69%; survivors only: -11.44%
```

Results on synthetic prices show that the code runs. They are not evidence that
any strategy works. What the pipeline covers and leaves out is in
`docs/research-pipeline-spec.md`.

Target, not yet runnable:

```bash
cp .env.example .env                 # add your own keys
cp config/limits.example.yaml config/limits.yaml   # set your own risk limits
uv run python -m pipeline.ingest     # fill the local database
uv run streamlit run dashboard/app.py
```

Connecting a brokerage account, scheduling the daily cycle with launchd, and
serving the dashboard over Tailscale will be covered in `docs/` as they are
built.
