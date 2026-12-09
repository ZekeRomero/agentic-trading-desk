# Trading Desk

A local, multi-agent research and trading desk for US stocks, built on Claude
Code. Scripts scan the whole market and do all the math; a small team of agents
reads the news and filings behind the shortlist, argues each idea, sizes it
against hard risk limits, and places the trade. Every trade has a written
analysis you can open from the dashboard.

> **Status: early build.** The safety guard, the design, and the first slice of
> the deterministic research pipeline exist: price adapters, the universe floor,
> two price factors, factor evaluation, and a long-only backtest, run from one
> command on synthetic or local-file prices. There is no database, no live data
> feed, no agent, no dashboard, and no order gate yet. Nothing here has been run
> on real market data.

> **Not investment advice.** This is a personal engineering project. Published
> research finds most LLM trading agents do not beat holding an index fund.
> Run it only with money you can afford to lose entirely.

## How it works

1. **Scan (scripts).** Nightly jobs pull prices, SEC filings, and news for the
   whole US market and score every liquid stock with documented factors.
2. **Shortlist (scripts).** Screens cut thousands of tickers to a few dozen
   worth an agent's attention, plus anything already held.
3. **Evidence (agents, in parallel).** A news researcher and a fundamental
   analyst each score the shortlist separately, with sourced facts.
4. **Thesis and challenge.** The portfolio manager drafts a proposal; a skeptic
   tries to break it.
5. **Risk.** The risk manager sizes the position from the account's bankroll
   and the distance to the invalidation level, and can resize or veto.
6. **Execute.** One execution agent places approved orders through a code gate.
7. **Grade.** Scripts mark every past call to market and feed the results back
   into each agent's lesson file.

Design detail: `Local Agentic Trading Research Team — Plan & Implementation.md`.

## Safety model

- Agents can read brokerage data and place stock orders that pass the order
  gate. They can never deposit, withdraw, or transfer money.
- Brokerage tools are default-deny: `.claude/hooks/robinhood_guard.py` blocks
  every tool not on a read allowlist, and logs every call.
- Only money placed in the broker's dedicated agent account can be traded.
- A pause switch stops all new orders; a drawdown limit trips it automatically.
- No account numbers, balances, keys, or trade history are stored in this
  repository. They live in gitignored local files.

## Requirements

- macOS (a machine that stays on, e.g. a Mac mini, as the host)
- [Claude Code](https://code.claude.com) with a paid plan
- Python 3.12 and [uv](https://docs.astral.sh/uv/)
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
```

The run prints a report and writes `report.txt` and `report.json` to
`data/reports/` (gitignored). A CSV needs the columns `date,ticker,close,volume`
with split- and dividend-adjusted closes, and must include the benchmark ticker.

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
serving the dashboard over Tailscale are covered in `docs/` as they are built.
