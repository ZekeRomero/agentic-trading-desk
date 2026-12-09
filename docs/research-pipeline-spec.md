# Research pipeline spec

What `pipeline/` implements today, measured against the standard open-source
quant research workflow (a point-in-time factor pipeline, a factor tear sheet,
an event-driven backtester, and a performance tear sheet — the roles played by
Zipline's Pipeline, Alphalens, Zipline, and Pyfolio). Written from their public
documentation; no code or text is taken from them.

Results from this pipeline on synthetic data show that the code runs. They are
not evidence that a strategy works. Not investment advice.

## The loop

`ingest → universe floor → factors → cross-sectional scores → factor evaluation → backtest → report`

Run it with `uv run python -m pipeline run`.

## Implemented

| Workflow feature | Here | Notes |
| --- | --- | --- |
| Data behind one loader interface | `pipeline/ingest/` | `PriceSource` protocol; CSV, synthetic, and yfinance adapters. Canonical bars: `date, ticker, close, volume`, with `close` already adjusted |
| Universe screen applied before factors | `pipeline/universe.py`, `config/universe.yaml` | Minimum price and minimum median dollar volume over a trailing window |
| Point-in-time factors over a trailing window | `pipeline/factors/price.py` | 12-1 momentum (trend) and low volatility. The row for date t uses closes up to t only |
| Cross-sectional rank and z-score | `pipeline/factors/cross_section.py` | Computed inside the eligible universe; z-scores capped at ±3; equal-weight composite |
| Information coefficient | `pipeline/factors/evaluate.py` | Spearman rank correlation per period, with mean, t-statistic, and hit rate |
| Mean forward return by quantile, top-minus-bottom spread | same | Equal-count buckets, equal-weight means |
| Turnover | same | Share of the top bucket that is new each period, plus rank autocorrelation |
| Orders fill after the bar that produced the signal | `pipeline/backtest/engine.py` | Trades happen at the close `trade_lag` days (at least 1) after the signal date |
| Transaction costs | same | Flat rate in basis points on every dollar bought or sold |
| Benchmark comparison and performance summary | `pipeline/backtest/metrics.py`, `pipeline/report.py` | CAGR, annualised volatility, Sharpe (risk-free rate 0), max drawdown, turnover, excess return; text and JSON output |

## Choices that differ from the reference tools

- **Forward returns start after the lag.** Factor evaluation measures the return
  from the close one day after the score, the same entry the backtest uses, so
  the two cannot disagree about what was tradable.
- **Non-overlapping evaluation periods.** A 21-day forward return is sampled
  every 21 days. Overlapping windows would count the same days many times and
  overstate the t-statistic.
- **Long-only, unlevered.** The backtest holds the top N names at equal weight
  and keeps any shortfall in cash. The top-minus-bottom spread is reported as a
  diagnostic only; the desk cannot short, so it is not a tradable return.
- **Look-ahead is tested, not assumed.** The suite alters prices after a
  cut-off date and asserts that every earlier factor value, eligibility flag,
  portfolio weight, and portfolio value is unchanged.

## Deliberately left out

| Left out | Why |
| --- | --- |
| Short side, leverage, factor-weighted long-short portfolios | The desk is long stock only, with no shorting and no margin |
| Sector grouping and sector-neutral returns | Needs sector data, which no ingested source provides yet |
| Volume-limited fills, slippage and market-impact models | The desk trades small sums in liquid names once the floor is applied; a flat cost keeps the accounting checkable by hand. Revisit before trusting results on thin names |
| Intraday bars, a trading calendar, order types | The desk does not trade intraday. Dates are whatever the price file contains |
| Split and dividend adjustment, delisting returns | Adapters must supply adjusted closes. Free sources drop delisted stocks, so real-data backtests carry survivorship bias; the report says so each time |
| Quality, value, and insider-buying factors; short-term reversal | The first three need filings data that is not ingested yet. Reversal is not among the signals the plan endorses |
| Parameter search, held-out period handling | Nothing is fitted in this slice. The plan's held-out period, looked at once, comes with the first parameter that is tuned |
| Position sizing from invalidation levels, risk limits | Belongs to `pipeline/risk/` in a later phase |
| A database | This slice reads files and writes a report. DuckDB arrives with the scheduled ingest job |
| Plots, return-attribution tear sheets | Plain text and JSON are enough until the dashboard exists |
| Language-model calls | By rule: numbers come from scripts |

## Known limits

- Costs shrink the whole portfolio in proportion instead of being paid from cash.
- A held stock whose price goes missing is carried at its last price until the
  next rebalance, which understates a real delisting loss.
- The yfinance adapter has never been run against the live service.
- The universe floors and the 10 bps cost are starting values, not calibrated.
