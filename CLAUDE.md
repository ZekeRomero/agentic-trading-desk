# Trading Desk

## Why

A personal research desk for US stocks. Specialist agents gather evidence,
argue it, and publish trade proposals with a holding period of weeks to
months. In the testing stage the desk places its own trades with a small sum
the human has set aside, and the human can read the full analysis behind
every one.

## Hard rules

- The desk trades autonomously, inside a gate. An order may be placed only
  when all of these hold: a proposal with a full written analysis is already
  published; the Risk Manager approved it; the order matches that proposal's
  ticker, side, and amount; it is inside `config/limits.yaml`; and the pause
  switch is off. The gate is code, not an agent's judgment.
- Only the execution agent holds order tools. Agents that read news or web
  pages never do.
- Trade only the Agentic account, and only long stock. No options, no short
  selling, no margin.
- The order gate is not built yet. Until it exists and is tested, every order
  tool stays blocked by the guard.
- Never deposit, withdraw, or transfer money or assets, in or out of any
  account. No exceptions and no approval path.
- Robinhood is default-deny. `.claude/hooks/robinhood_guard.py` blocks every
  Robinhood tool not listed in `config/robinhood_read_tools.txt`. Never edit
  that file, `config/limits.yaml`, or the guard's hook entry in
  `.claude/settings.json`; only the human does. If the guard blocks a call,
  report it; do not look for another route.
- Every trade has a full analysis the human can open from the dashboard: the
  thesis, the evidence with sources, the bear case, the invalidation level,
  the time horizon, and how the size was derived. It is written and saved
  before the order is placed, and never edited afterwards. No analysis, no
  trade. Sells need one too.
- Numbers come from scripts in `pipeline/` or a cited source. Do not compute or
  estimate returns, exposure, or prices in your head.
- Never commit secrets. API keys live in `.env`, which is gitignored.
- This repository is public-facing. Nothing personal goes in a tracked file:
  no names, emails, account numbers, balances, positions, or trade history.
  Those live only in gitignored paths (`data/`, `logs/`, `.env`,
  `config/limits.yaml`). Commit `*.example` versions instead.

## Testing stage (current)

- A small sum of real money. The goal is percentage growth, always compared
  with SPY.
- Universe: the whole US market. Scripts scan everything and shortlist a few
  dozen names; agents only study the shortlist and held names. Apply the
  minimum price and volume floor before any agent sees a ticker.
- No fixed position count. A script sizes each position as a share of the
  bankroll from the risk budget and the distance to the invalidation level.
  The ceilings in `config/limits.yaml` still bind.
- Long stock only, in fractional shares. No options and no short selling; do
  not build the options agent or options data yet.
- The Portfolio Manager proposes allocation; the Risk Manager checks it against
  `config/limits.yaml` and can resize or veto. A Risk Manager approval is what
  releases an order; the human reviews afterwards and can pause the desk.
- Track every proposal in the paper portfolio too, approved or not. The real-money sum is too
  small a sample on its own.

## Build approach

Start small. Get the thinnest slice working end to end (one data source, one
agent, one dashboard page) before adding agents, feeds, or automation. Do not
build ahead of the current phase.

## Where it runs

- Mac mini: the host. Listener, database, scheduled cycles, and dashboard run
  here as launchd services.
- MacBook: development, and viewing the dashboard over Tailscale. Do not bind
  the dashboard to `0.0.0.0`.
- Claude Max ($100/month) is the model budget. Keep `ANTHROPIC_API_KEY` unset
  on the host so runs use the subscription.

## Status

The design is in `Local Agentic Trading Research Team — Plan & Implementation.md`;
its "Decisions and revisions" section overrides the rest of that document.
The layout below is the target; only what is listed here exists. Update this
section as pieces land.

Built (see `docs/research-pipeline-spec.md` for scope and limits):

- `pipeline/ingest/` — `PriceSource` interface for daily bars; CSV adapter;
  seeded SYNTHETIC generator (with seeded delistings); yfinance adapter (never
  run against the live service, needs `uv sync --extra yfinance`); Stooq
  adapter with a cache in `data/cache/stooq/` and the `fetch` command (never
  run against the live service; tested only on made-up fixtures; whether its
  closes are adjusted is unverified). Optional bar columns: `delist_return`,
  and `unadjusted_close` with `unadjusted_volume`.
- `pipeline/delisting.py` — delisting returns booked on the row after a
  stock's last bar, in the backtest and in factor evaluation; the report
  reruns the backtest without delisted names as a survivorship check.
- `config/universe.yaml` and `pipeline/universe.py` — price and dollar-volume
  floor, applied before factors; uses unadjusted prices when supplied.
- `pipeline/factors/` — 12-1 momentum, low volatility, cross-sectional z-score
  and composite; evaluation (rank IC, quantile returns, turnover).
- `pipeline/backtest/` — daily close-to-close, long-only top-N backtest with
  lagged trades and proportional costs, compared with a benchmark; performance
  metrics annualised from dates, plus beta, alpha, tracking error, and
  information ratio.
- `uv run python -m pipeline run` — the whole loop on synthetic or CSV prices;
  writes a text and JSON report to `data/reports/`.
- `tests/` — includes look-ahead tests; keep them passing when touching factors,
  the universe mask, or the backtest.
- `.github/workflows/ci.yml` — tests and ruff with `uv`, and a gitleaks
  secret scan.

Not built: Newey-West and IC-decay evaluation, hold bands and alternative
weighting or cost models, held-out and walk-forward validation, the deflated
Sharpe ratio, the HTML tear sheet (see the spec's "Next"), DuckDB and SQLite
stores, `python -m pipeline.ingest`, EDGAR and news ingest, fundamentals-based
factors, the insider classifier, `pipeline/events/`,
`pipeline/risk/`, `limits.example.yaml`, schemas, agents, commands, the MCP
server, the dashboard, and the order gate. No result from real market data
exists; synthetic results are not evidence.

`.claude/` is excluded from ruff in `pyproject.toml` so lint and format never
rewrite the guard.

## What (target layout)

- `pipeline/` — Python, no LLM calls. `ingest/` (one adapter per data vendor),
  `news/` (feed listener, de-dup, ticker matching), `factors/`, `events/`
  (event studies), `risk/`, `backtest/`.
- `.claude/agents/` — one Markdown file per agent. `portfolio-manager` is the
  orchestrator; start desk runs with `claude --agent portfolio-manager`. It is
  not the project default, so build sessions stay ordinary sessions.
- `.claude/commands/` — `/daily-cycle`, `/weekly-cycle`, `/deep-dive TICKER`.
- `.claude/hooks/` — `robinhood_guard.py` (exists).
- `mcp/market_data/` — local MCP server giving agents quotes, bars, and chart
  summaries from the database.
- `config/` — `universe.yaml` (screening rules: price and volume floors),
  `limits.yaml` (risk ceilings; gitignored, with `limits.example.yaml`),
  `robinhood_read_tools.txt` (exists; read allowlist).
- `data/desk.sqlite` — live state: news events, agent messages, proposals.
  SQLite in WAL mode, because several processes read while one writes.
- `data/desk.duckdb` — analytics: prices, filings, factors. One writer (the
  ingest job); everything else opens it read-only.
- `signals/`, `debates/`, `theses/`, `playbooks/`, `journal/` — agent outputs.
  Treat past theses and journal entries as append-only.
- `dashboard/` — Streamlit app.
- `logs/robinhood_audit.jsonl` — every Robinhood call, allowed or blocked.

## How

- Python 3.12 managed with `uv` (not yet installed on the MacBook). Run things
  with `uv run <command>`.
- Tests: `uv run pytest`. Lint and format: `uv run ruff check --fix` and
  `uv run ruff format`. Run both before calling a change done.
- New data vendor: add an adapter under `pipeline/ingest/` behind the existing
  interface. Do not call vendor APIs from anywhere else.
- Agent outputs are JSON that validates against `schemas/`. Change the schema
  first, then the agent.
- Agents talk through the message table in `desk.sqlite`, not free-form chat:
  post findings, questions, and disagreements there, and read it at the start
  of each run.
- Free sources first. Ask before adding a paid service or a new dependency.
