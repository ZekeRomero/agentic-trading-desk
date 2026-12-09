# Research pipeline spec

What `pipeline/` implements today, measured against the standard open-source
quant research workflow (a point-in-time factor pipeline, a factor tear sheet,
a backtester, and a performance tear sheet — the roles played by Zipline's
Pipeline, Alphalens, Zipline, and Pyfolio). Written from their public
documentation; no code or text is taken from them. The backtester here is a
daily, vectorised, close-to-close simulation, not an event-driven one: there is
no order book, no event queue, and no intraday sequencing.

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
| Point-in-time factors over a trailing window | `pipeline/factors/price.py` | 12-1 momentum (trend) and low volatility. The row for date t uses closes up to t only. Low volatility needs a full 126-day window of listing history and at least 90% of the returns in it, so a few missing bars do not blank a stock for six months |
| Cross-sectional rank and z-score | `pipeline/factors/cross_section.py` | Computed inside the eligible universe; z-scores capped at ±3; equal-weight composite |
| Information coefficient | `pipeline/factors/evaluate.py` | Spearman rank correlation per period, with mean, plain one-sample t-statistic, and hit rate |
| Mean forward return by quantile, top-minus-bottom spread | same | Equal-count buckets, equal-weight means |
| Turnover | same | Share of the top bucket that is new each period, plus rank autocorrelation |
| Daily close-to-close backtest; orders fill after the bar that produced the signal | `pipeline/backtest/engine.py` | Vectorised over daily closes. Trades happen at the close `trade_lag` days (at least 1) after the signal date. A holding is valued at its last valid close, so the move across a price gap is booked the day the price returns |
| Transaction costs | same | Flat rate in basis points on every dollar bought or sold. Portfolio and benchmark both start at 1.0 at the close before the first trade, so every return includes the cost of the first purchase |
| Turnover | same | Headline: one-way annual turnover excluding the initial build. Also reported: two-sided annual turnover including the initial build, the amount costs are charged on |
| Performance summary | `pipeline/backtest/metrics.py`, `pipeline/report.py` | Total return, CAGR, annualised volatility, Sharpe (risk-free rate 0), max drawdown. Years come from the dates, (last − first) / 365.25 days, and periods per year are inferred from the dates; a series without dates falls back to 252 rows per year |
| Benchmark comparison | same | Excess total return and excess CAGR; beta, annualised alpha, tracking error, and information ratio from an ordinary least-squares regression of daily portfolio returns on benchmark returns (risk-free rate 0, no standard errors). Text and JSON output |

## Choices that differ from the reference tools

- **Forward returns start after the lag.** Factor evaluation measures the return
  from the close one day after the score, the same entry date the backtest
  uses. The two still treat missing prices differently; see Known limits.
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
- **Evaluation and backtest disagree about names with missing prices.** Factor
  evaluation drops a name from a period when its price is missing at the start
  or the end of that period. The backtest keeps holding it. A stock that stops
  trading mid-period is therefore absent from the IC and quantile returns but
  still in the portfolio.
- **Missing prices in the backtest.** A holding is valued at its last valid
  close. A gap that ends is handled correctly: the whole move is booked on the
  day the price returns. A name whose price never returns is carried at its
  last close for the rest of the run, or until a rebalance drops it, and is
  then sold at that stale price. No delisting return is applied, so a real
  delisting loss is missing and the result is too high. A trade on a day with no
  price is likewise booked at the last valid close.
- **The universe screen carries look-ahead on adjusted prices.** The price floor
  and the dollar volume are computed on whatever closes are supplied. Split- and
  dividend-adjusted closes rescale past prices using corporate actions that
  happened later, so the screen on a past date does not see the price a trader
  saw that day. Fixing this needs unadjusted closes for the screen alongside
  adjusted closes for returns.
- **IC t-statistics are optimistic.** They assume the sampled periods are
  independent and make no adjustment for the number of factors or settings
  examined (no multiple-testing correction).
- Alpha and beta are point estimates with no standard errors; annualised alpha
  is the daily intercept times the inferred number of periods per year, not
  compounded.
- One-way turnover is half the two-sided figure. That is exact while the
  portfolio is fully invested and an average of buys and sells when cash is
  being added or raised.
- Low volatility ignores the move across a missing bar, so a jump hidden in a
  gap does not raise a stock's measured volatility.
- The benchmark is invested from the close before the portfolio's first trade
  and pays no costs; the portfolio is in cash for that one day.
- The yfinance adapter has never been run against the live service.
- The universe floors and the 10 bps cost are starting values, not calibrated.

## Next

Not implemented; listed so the gaps above have an owner:

- Delisting returns, so a stock that stops trading books a loss instead of
  being carried at its last price.
- A long-short (top-minus-bottom) return series, as a diagnostic alongside the
  long-only portfolio.
- Newey-West (autocorrelation-robust) standard errors for IC and alpha, and a
  multiple-testing adjustment.
- Factor neutralisation (sector, size, beta) before scoring.
- Unadjusted closes for the universe screen.
