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

Run it with `uv run python -m pipeline run`. `uv run python -m pipeline fetch
--tickers ...` fills a local Stooq cache and writes a bars CSV (never run
against the live service; see below).

## What the research changed

Sources were public documentation and well-known papers; nothing is copied.

- **Delisting returns (adopted).** Shumway (1997, *Journal of Finance*, "The
  Delisting Bias in CRSP Data") showed that missing returns for stocks
  delisted for poor performance bias measured returns upwards. Standard
  practice is to book a delisting return on the period after the last trade.
  Here a source may supply `delist_return` on a stock's last bar; it is booked
  on the next row in both the backtest and the forward returns used for
  factor evaluation, so the two now agree on delisted names.
- **Survivorship bias is measured, not only warned about.** When delistings are
  present, the report reruns the backtest with every delisted name removed, as
  a source that lists only today's survivors would, and prints both results.
- **Unadjusted prices for the screen (adopted).** Adjusted closes rescale the
  past with later corporate actions, so screening on them leaks the future.
  When a source supplies `unadjusted_close` and `unadjusted_volume`, the
  universe screen uses them; returns still come from adjusted closes.
- **Free daily prices: Stooq (adopted, untested live).** Public descriptions
  give a per-symbol endpoint, `https://stooq.com/q/d/l/?s=<symbol>.us&i=d`,
  returning CSV headed `Date,Open,High,Low,Close,Volume`. A third-party API
  catalogue (apis.io) states that an API key from a form on the site has been
  required since early 2026, that a daily request quota applies, and that use
  is free for non-commercial purposes; this was not checked against Stooq's
  own terms, which the owner should read before use. No public source found
  says whether `Close` is split- and dividend-adjusted, and no evidence was
  found that Stooq keeps history for delisted US stocks; both are recorded as
  limits below.
- **Secret scanning in CI.** gitleaks-action v2's README: checkout with full
  history (`fetch-depth: 0`), pass `GITHUB_TOKEN`; a free `GITLEAKS_LICENSE`
  is needed only for organisation-owned repositories.

## Implemented

| Workflow feature | Here | Notes |
| --- | --- | --- |
| Data behind one loader interface | `pipeline/ingest/` | `PriceSource` protocol; CSV, synthetic, yfinance, and Stooq adapters. Canonical bars: `date, ticker, close, volume`, with `close` already adjusted. Optional: `delist_return` (final bar only, at least -100%), and `unadjusted_close` with `unadjusted_volume` (together or not at all), all validated at the boundary |
| Delisting returns | `pipeline/delisting.py` | Booked on the row after the last bar in the backtest (the position then turns to cash and is never bought again) and in forward returns (the period ends at the delisting proceeds). Synthetic data delists a seeded 10% of names in the second half, with returns drawn from -80% to +10%, using a separate random stream so other prices are unchanged |
| Survivorship check | `pipeline/report.py` | Backtest rerun without the delisted names; both total returns reported |
| Unadjusted screen | `pipeline/universe.py` (`screen_inputs`) | Unadjusted close and volume used for the floors when supplied |
| Free price source with cache | `pipeline/ingest/stooq_source.py`, `fetch` CLI command | Strict CSV parsing (exact header, ISO dates, positive prices, high/low consistency, increasing dates, known error bodies). Only valid downloads are cached, under gitignored `data/cache/stooq/`. The API key comes from `STOOQ_API_KEY` and never reaches the cache or an error message. Tested only against made-up fixtures |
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
| Split and dividend adjustment; a source of delisting returns | Adapters must supply adjusted closes. The code applies delisting returns, but no free source ingested here supplies them, so real-data backtests still carry survivorship bias; the report says so each time |
| Quality, value, and insider-buying factors; short-term reversal | The first three need filings data that is not ingested yet. Reversal is not among the signals the plan endorses |
| Parameter search, held-out period handling | Nothing is fitted in this slice. The plan's held-out period, looked at once, comes with the first parameter that is tuned |
| Position sizing from invalidation levels, risk limits | Belongs to `pipeline/risk/` in a later phase |
| A database | This slice reads files and writes a report. DuckDB arrives with the scheduled ingest job |
| Plots, return-attribution tear sheets | Plain text and JSON are enough until the dashboard exists |
| Language-model calls | By rule: numbers come from scripts |

## Known limits

- Costs shrink the whole portfolio in proportion instead of being paid from cash.
- **Stocks that stop trading without a delisting return.** Where a source
  gives `delist_return`, evaluation and backtest agree. Where it does not,
  factor evaluation drops the name from the period while the backtest carries
  it at its last valid close until a rebalance sells it at that stale price, so
  a real delisting loss is missing and the result is too high. A delisting on
  the last row of the data has no later row and is ignored.
- **Missing prices in the backtest.** A gap that ends is handled correctly: the
  whole move is booked on the day the price returns. A trade on a day with no
  price is booked at the last valid close.
- **The universe screen carries look-ahead unless unadjusted prices are
  supplied.** With adjusted closes only, the floors see past prices rescaled by
  later corporate actions; the report prints a warning in that case. None of
  the current adapters (CSV aside) supplies unadjusted columns.
- **The survivorship check is a rerun, not a correction.** It shows how much
  dropping the delisted names changes the result on the data supplied; on a
  source that already lacks delisted names it cannot see anything.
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
- The yfinance and Stooq adapters have never been run against the live
  services. Whether Stooq's `Close` is adjusted is unverified; its ticker
  mapping (lower case plus `.us`) is taken from public descriptions.
- The universe floors and the 10 bps cost are starting values, not calibrated.

## Next

Not implemented; listed so the gaps above have an owner. The first five come
from the current build request and were deferred for time:

- **Factor evaluation depth.** A top-minus-bottom quantile return series with
  Newey-West (1987, *Econometrica*) standard errors written by hand; IC at
  several horizons (decay); IC by sub-period; all factors on one date grid;
  and a multiple-testing note that states the hurdle used (Harvey, Liu and Zhu,
  2016, *Review of Financial Studies*, argue for t above about 3) and how many
  factors and variants were tried.
- **Portfolio construction options.** Hold bands (buy top N, sell below rank
  M), score or inverse-volatility weights with a per-name cap, and a
  spread-aware cost that scales with a liquidity bucket, compared net of cost
  on the same data.
- **Validation tooling.** An in-sample / held-out split fixed in config before
  any run, walk-forward evaluation, bootstrap intervals for Sharpe and excess
  return, and the deflated Sharpe ratio (Bailey and López de Prado, 2014)
  given the number of variants tried; the report would lead with held-out
  figures.
- **A tear sheet.** `python -m pipeline report` writing self-contained HTML
  with hand-drawn inline SVG (equity vs benchmark, drawdown, rolling beta,
  quantile bars, IC decay) plus Markdown, caveats first.
- **A source of delisting returns and unadjusted prices** for real data. The
  code path exists; no free source here supplies them.
- Factor neutralisation (sector, size, beta) before scoring.
