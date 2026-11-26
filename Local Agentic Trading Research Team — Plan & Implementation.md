# Local Agentic Trading Research Team — Plan & Implementation

Nov 24, 2026 · @Zeke

## Decisions and revisions (Nov 24, 2026)

This section overrides anything below that conflicts with it.

**Decided**

- **Host.** The Mac mini runs the listener, database, scheduled cycles and dashboard as launchd services. The MacBook is for development and for viewing the dashboard over Tailscale. The dashboard is never bound to `0.0.0.0`.
- **Budget.** Claude Max at $100 a month replaces the Pro assumptions below. Agent work still starts small: a shortlist of a few dozen names and a few cycles a day.
- **Robinhood.** The live connection replaces CSV export, under three rules:
  - The team trades autonomously (decided Nov 25): no per-trade approval from you. Every order must pass the order gate below. Until that gate is built and tested, order tools stay blocked.
  - Agents can never deposit, withdraw or transfer money. There is no approval path for this.
  - Every buy, sell or options proposal carries a written analysis: thesis, evidence with sources, bear case, invalidation level, horizon, and how the size was derived.
- **Build order.** Start small: the thinnest slice that runs end to end (one data source, one agent, one dashboard page) comes before more agents, feeds or automation.

**Testing-stage mandate (Nov 25, 2026)**

- **Capital.** A small test sum in the Agentic account. More is added only after the strategy is consistent, and only by you. The amount is not recorded in this repository.
- **Universe.** The whole US market; the desk finds its own tickers. Scripts scan every listed stock nightly and cut the list to a few dozen for the agents, because an agent reading thousands of tickers a day is neither affordable nor useful. Stocks below a minimum price and daily trading volume are excluded: thinly traded names are easy to manipulate and expensive to trade. Held names are always covered.
- **Finding and timing.** News and filings say what changed; the factor formulas (trend, quality, value, insider buying, volatility) say where the numbers agree. Entries and exits use a price zone and an invalidation level set in advance, checked daily. The desk does not trade intraday.
- **Goal.** Percentage growth of the portfolio, always shown next to SPY over the same period.
- **Instruments.** Long stock only, in fractional shares. No options and no short selling in this stage; the Options Strategist is not built.
- **Allocation.** The Portfolio Manager proposes how the money is split across positions and cash. The Risk Manager checks each proposal against `limits.yaml` and can resize or veto. You approve or reject the result.
- **Sizing.** The desk decides how many positions to hold and how large each is. There is no fixed position count. Each size is computed by script as a share of the bankroll: the risk budget for one trade divided by the distance from entry to the invalidation level, then scaled down for volatile stocks and low conviction. A far-away invalidation level means a smaller position.
- **Limits.** The desk sizes inside ceilings it cannot change, set by you in `limits.yaml`: the most one trade may lose, the most one position or one sector may hold, a cash floor, a daily order cap, and the drawdown that pauses the desk. Without these, one confident mistake could take the whole account.
- **Evidence.** A handful of positions on a small account is too small a sample to tell skill from luck. Every proposal, approved or not, is also tracked in the paper portfolio, and the decision to add money rests on that wider record.
- **Bar for adding money.** To be set before results come in. Proposed: three months of forward results in which the paper portfolio beats SPY and no limit was breached.

**How the Robinhood rules are enforced**

- Money in the Agentic account is the only money a connected agent could ever trade. Keep only the test sum there; with money there, the guard below is the block that matters.
- `.claude/hooks/robinhood_guard.py` blocks every Robinhood tool unless its exact name is in `config/robinhood_read_tools.txt`. The list starts empty. Tools whose names contain an order or money-movement word are blocked even if listed. Every call is logged to `logs/robinhood_audit.jsonl`.
- After connecting, read the tool list in `/mcp`, add only the read tools to the allowlist, and add each transfer tool to `permissions.deny` by name as a second block.
- **Order gate (to build).** Code, not an agent, decides whether an order goes out. The guard lets an order tool through only when all of these hold; anything else is blocked and logged:
  - a proposal with a full analysis was published before the order;
  - the Risk Manager approved it, and it has not been executed yet;
  - the order matches the proposal: same ticker, same side, amount no larger;
  - it is long stock, inside every limit in `limits.yaml`, and under a daily cap on the number of orders;
  - the pause switch is off.
- **Pause switch.** A button on the dashboard (and a file on the host) that stops all new orders at once. The drawdown limit trips it automatically.
- **The real ceiling is the account balance.** With autonomous trading there is no confirmation step on Robinhood's side, so the most that can be lost is whatever sits in the Agentic account. Put in only what you accept losing entirely.
- **Only one agent executes.** A single execution agent holds the order tool. Agents that read news or web pages never hold it, because text they read could be written to manipulate them.
- **Money.** Only what you put in the Agentic account can be traded. Deposit, withdrawal and transfer tools stay blocked with no approval path.
- Only the Risk Manager and Scorekeeper list Robinhood tools in their `tools:` line.
- Not yet verified: the server's real tool names, and whether it exposes any transfer tool. Both are checked at connection time, before any tool is allowlisted.

**Added dashboard page: Trades and approvals**

| Section | Shows |
| --- | --- |
| Desk controls | The pause switch, and today's orders against the daily cap |
| Proposals | Each proposal with its full analysis and the Risk Manager's decision: approved, resized or vetoed, with the reason |
| Live trades | Open positions tied to the proposal that led to each: entry, current price, gain or loss, distance to invalidation. "See more" opens the full analysis, the debate and the news since entry |
| Past trades | Closed positions with entry, exit, result, holding period, and whether the thesis played out or was invalidated |
| Decision record | Every Risk Manager decision and every order: proposal, decision, when, the order placed, and the fill Robinhood reported. Also every time you paused or resumed the desk |
| Performance | Portfolio return over 1D, 7D, 1M, 3M, 6M, YTD and since start, each next to SPY |

How it works:

- **Approvals are an append-only table** in `desk.sqlite`. A row is never edited or deleted; a changed mind is a new row.
- **Trades are matched, not placed.** You place the order by hand, then a script matches Robinhood's order history to the approved proposal. Orders with no proposal behind them are shown as "your own trade", so the record is complete.
- **Returns are computed by script** from daily portfolio values, and adjusted for deposits and withdrawals so that adding cash does not look like a gain.
- **Depends on Robinhood read tools** for positions, order history, portfolio value history and transfer history. If value history is not available, the host records a daily snapshot and the longer periods fill in over time.
- **Build order.** The approvals table and the Awaiting decision section come with the first proposals. Live trades, past trades and performance come once Robinhood is connected.

**Agent pipeline for the testing stage (Nov 25, 2026)**

This replaces the twelve-agent roster and daily cycle below until the scorecard shows a need for more.

Rules for passing information:

- **Records, not conversation.** Each agent writes one structured record to the shared store. The next agent reads those records and the raw evidence directly, never another agent's summary of them. The orchestrator routes work; it does not paraphrase.
- **Parallel where the work is independent, in sequence where it depends on what came before.**
- **Evidence agents do not see each other's output.** Agreement between them only means something if they reached it separately.
- **Each agent sees only what its job needs.** The agent that places orders sees an order ticket and nothing else.
- **Scripts do everything mechanical** between the agents: ingest, factor scores, screening, sizing math, grading.

The first team is five agents:

| Agent | Reads | Writes | Tools it holds |
| --- | --- | --- | --- |
| News and Catalyst Researcher | Flagged headlines, filings, the web | Evidence record per ticker: score -2 to +2, confidence, three sourced facts, what would change its mind | Database read, web. No Robinhood |
| Fundamental Analyst | Filings and reported financials | The same evidence record, from fundamentals | Database read |
| Portfolio Manager (orchestrator) | All evidence records, factor scores, open positions | Draft proposal: direction, entry, invalidation level, horizon, catalysts, proposed size. Then the final analysis | Database read, can start the other agents |
| Skeptic | The same evidence and the draft proposal | The strongest case against, the fact that would falsify the thesis, and a verdict: stands, weakened or broken | Database read |
| Risk Manager | Proposal, Skeptic's verdict, live positions, `limits.yaml` | Approve, resize or veto, with the reason | Database read, Robinhood read tools, the sizing script |

Plus one thin Execution agent that takes an approved order ticket, places it through the order gate and records the fill. It holds the order tool and nothing else.

Not agents at first: factor scores (a script), and grading (a script). Added later, one at a time, only if the scorecard shows a gap: Macro and Regime, Smart Money, Market Mood. Not built in this stage: Options Strategist, a separate Bull agent (the Portfolio Manager's draft is the bull case).

The daily cycle, after the close:

| Step | Who | Runs | Output |
| --- | --- | --- | --- |
| 0. Ingest | Scripts | Before anything else | Prices, filings and news in the database; material items flagged |
| 1. Evidence | News Researcher, Fundamental Analyst, factor script | In parallel, per ticker, blind to each other | One evidence record per agent per ticker |
| 2. Screen | Script | After step 1 | Shortlist: names where separate evidence families agree, plus any held name with material news |
| 3. Thesis | Portfolio Manager | Candidates in parallel | Draft proposal per candidate |
| 4. Challenge | Skeptic | Candidates in parallel | Verdict per draft. A "broken" verdict ends that candidate |
| 5. Risk | Risk Manager | One candidate at a time, strongest first | Approve, resize or veto. One at a time because each approval changes the exposure the next is checked against |
| 6. Execute | Execution agent | At the next market open | Order placed through the gate, fill recorded |
| 7. Monitor and grade | Scripts | Daily | Open positions checked against invalidation levels; past calls graded at 1, 5 and 20 days; lessons appended to each agent's lesson file |

Other paths:

- **Selling.** A hit invalidation level or a broken thesis creates a sell proposal that goes through steps 3, 5 and 6. It still needs a written analysis.
- **Event interrupt.** Material news on a held name during the day runs the News Researcher, then steps 3, 5 and 6 for that name only.
- **Questions between agents.** Any agent can post a question to another on the message board ("is the guidance cut confirmed in the 8-K?"). The Portfolio Manager may run one follow-up round inside a cycle; anything left waits for the next cycle. This is capped so a cycle always ends.
- **Weekly review.** The Portfolio Manager reads the week's grades and the lesson files, and writes what the desk got right and wrong.

**Design changes from the review**

- **Storage.** DuckDB allows one writing process, so a single shared file will not work. Live state (news events, agent messages, proposals) goes in SQLite in WAL mode; analytics (prices, filings, factors) stay in DuckDB with the ingest job as the only writer. Similar-event search uses a plain cosine scan, not the vector extension.
- **Agents talking to each other.** Subagents only report to their parent, and agent teams do not run unattended. Agents post findings, questions and disagreements to a message table and read it at the start of each run; the dashboard shows it as a live desk feed.
- **Learning for every agent.** Each agent score is a logged prediction, graded by script, with calibration tracked per agent. Each agent keeps a capped lesson file; a lesson needs several graded events behind it. Each call records the prompt version that made it.
- **Debate.** One round of bull and bear. The Scorekeeper measures whether debated theses do better than undebated ones.
- **Orchestrator.** `portfolio-manager` is not the project default agent. Desk runs start with `claude --agent portfolio-manager`.
- **Unattended runs.** Pin and test the scheduled `claude -p` command; its defaults are changing in ways that can skip agents and hooks.
- **Validation.** Free price data has no delisted stocks, so every backtest here carries survivorship bias. Forward paper results are the only evidence that counts.

## Bottom line

Build a research desk, not a trading bot: a Claude Code project where one orchestrator runs about ten specialist subagents, deterministic Python does all the math, and the output is a ranked list of trade theses that you place by hand in Robinhood.

Four findings shape the whole design.

- **Robinhood is now connectable, officially.** Since May 27, 2026 Robinhood runs its own MCP server. An agent gets read access to every account, and can only place orders inside a separate "Agentic" account you fund. Leave that account empty and block the order tools, and the connection is read-only in practice. Details in the Robinhood section.
- **LLM backtests lie.** Published multi-agent trading frameworks report strong backtests, but a 2025 study ([Profit Mirage](https://arxiv.org/abs/2510.07920)) found those returns vanish once the test period passes the model's training cutoff, because the model remembers how the stocks moved. The only honest test of the agent layer is forward paper trading.
- **Most published signals have decayed.** Across 97 published predictors, returns ran 58% lower after publication ([McLean and Pontiff, 2016](https://doi.org/10.1111/jofi.12365)). The system should stack several weak, well-documented signals and expect modest edges, not a secret formula.
- **News is the agents' real job.** Monday's Nvidia move (up 31% in a day on a CEO reinstatement, after falling about 23% the week he resigned) was pure event risk. No quant factor predicts that. What agents can do is read every filing and headline within minutes, classify it, and tell you whether a thesis just broke.

This document is engineering and research design, not investment advice; I am not a licensed advisor, and position sizes and risk limits below are configuration fields for you to set.

## The agent roster

Twelve agents cover the work: one orchestrator, seven that gather and score evidence, two that argue, one that can veto, and one that keeps score. Each is a Markdown file in `.claude/agents/` with its own tool allowlist and model.

| Agent | Job | Reads | Writes | Model |
| --- | --- | --- | --- | --- |
| Portfolio Manager (orchestrator) | Runs the daily and weekly cycle, assigns tickers, resolves disagreements, issues the final thesis list | Every agent's report | `theses/` and the decision journal | Strongest available |
| News and Catalyst Researcher | Reads headlines, 8-Ks, press releases, earnings calendars; classifies each event by type and materiality | News API, SEC EDGAR, web search | `signals/news.json` | Mid-tier |
| Fundamental Analyst | Reads 10-K/10-Q and transcripts; tracks revenue, margins, guidance, estimate revisions, valuation vs. history | EDGAR XBRL, fundamentals API | `signals/fundamentals.json` | Strong |
| Quant Strategist | Runs the factor scripts (momentum, quality, value, revisions, short interest); never computes numbers in its head | Price and fundamentals database | `signals/factors.json` | Mid-tier |
| Market Mood Reader | Scores sentiment and positioning: VIX level and term structure, put/call, breadth, short interest, retail chatter | Options and index data, social feeds | `signals/sentiment.json` | Cheap |
| Smart Money Tracker | Parses Form 4 insider trades, 13F and 13D/G filings, congressional disclosures | SEC EDGAR, House and Senate disclosure sites | `signals/flows.json` | Cheap |
| Macro and Regime Analyst | Labels the regime: rates, yield curve, credit spreads, dollar, Fed calendar | FRED, Treasury data | `signals/regime.json` | Mid-tier |
| Options Strategist | Only when a thesis exists: compares implied vs. realized volatility and proposes a defined-risk structure | Options chain data | Options leg in the thesis | Strong |
| Bull and Bear Debaters | Two agents argue each candidate from the same evidence file; the bear must name what would falsify the thesis | The candidate's evidence bundle | `debates/<ticker>.md` | Strong |
| Risk Manager | Checks every thesis against hard limits and current holdings; can veto, cannot be overruled by the orchestrator | Robinhood positions (read-only), limits config | Approve, resize, or veto | Strong |
| Scorekeeper | Marks every past thesis to market, attributes hits and misses to the signals that drove them | Thesis archive, prices | `scorecard.json` | Cheap |

Two rules keep this honest. Agents read and reason; Python scripts calculate, so every number is reproducible. And each agent writes a structured JSON file instead of chatting, which avoids the "telephone effect" the [TradingAgents paper](https://arxiv.org/abs/2412.20138) describes, where detail gets lost as agents pass prose to each other.

## How the agents work together

The orchestrator never forms an opinion from raw data; it only routes work, reads structured reports, and enforces the order below. Evidence agents run in parallel, debate runs in sequence, and the Risk Manager has the last word.

&#91;embedded content: daily cycle · ingest, 7 evidence agents, 6 steps\]

**The daily cycle (runs after the close, about 4:30 pm ET)**

1. **Ingest.** Python jobs pull prices, filings, news, options data and macro series into a local database. No LLM involved.
2. **Score.** The seven evidence agents run in parallel as subagents. Each writes one JSON file with a score from -2 to +2 per ticker, its confidence, and the three facts behind it.
3. **Screen.** A script combines the scores into a composite and keeps names where at least three independent signal families agree. The orchestrator adds any ticker with a material news event today.
4. **Debate.** For each candidate, the Bull and Bear agents each get the same evidence bundle and write one page. The bear must state the specific fact that would prove the bull wrong, and the reverse.
5. **Draft thesis.** The orchestrator writes a thesis card: direction, entry zone, invalidation level, target, time horizon (weeks to months), catalysts, and the kill criteria.
6. **Risk check.** The Risk Manager reads your live Robinhood positions and the limits file. It approves, resizes, or vetoes. A veto ends the idea for that day.
7. **Publish.** Approved cards go to the dashboard. You decide and place any order yourself.
8. **Monitor.** Every open thesis is re-checked daily against its kill criteria. A broken thesis raises an alert; it never fixes itself silently.

**The weekly cycle (Sunday)** re-ranks the full universe on the slow factors, refreshes 13F and insider data, and has the Scorekeeper grade every past call.

**Event interrupts.** An 8-K, an earnings release, or a move beyond a set threshold on a held or watched name triggers a short out-of-cycle run of the News Researcher, Fundamental Analyst and Risk Manager only.

**Rules the orchestrator enforces**

- No thesis without a written invalidation level and time horizon.
- No number in a report that did not come from a script or a cited source.
- Disagreement is recorded, not averaged away. If the debate is split, the card says so.
- The orchestrator cannot override a risk veto. Only you can, and it is logged.

## What moves prices, and which signals hold up

Over weeks to months, prices move on four things: changes in expected earnings, changes in the discount rate, positioning and flows, and surprise events. The table lists the signals worth building first, with what the research says about each. Rows without a link are long-established findings stated from general knowledge; verify before relying on them.

| Signal | What it measures | Horizon | What the evidence says | Owner |
| --- | --- | --- | --- | --- |
| Price momentum (12 months, skipping the last one) | Winners keep winning | 3 to 12 months | One of the most replicated factors, but prone to sharp reversals after market crashes | Quant |
| Earnings estimate revisions | Analysts raising or cutting forecasts | 1 to 6 months | Well documented; overlaps heavily with momentum | Fundamental |
| Post-earnings drift | Price keeps moving after a surprise | Days to 60 days | Contested: one study finds it gone in large stocks since 2006, two 2025 papers say it survives ([UCLA Anderson Review](https://anderson-review.ucla.edu/is-post-earnings-announcement-drift-a-thing-again)). Treat as weak in large caps | Quant |
| Quality and profitability | High margins, low accruals, low leverage | 6 to 24 months | Durable in academic work; slow and unexciting | Fundamental |
| Value | Cheap vs. fundamentals | 1 to 5 years | Long history, but weak for much of the past decade and a half. Use as a filter, not a trigger | Fundamental |
| Opportunistic insider buying | Executives buying outside their usual pattern | 1 to 6 months | Strong: about 0.82% per month abnormal return, vs. roughly zero for routine trades ([Cohen, Malloy, Pomorski](https://www.nber.org/papers/w16454)). Insider selling is far less informative | Smart Money |
| High short interest | Heavy bets against a stock | 1 to 6 months | Heavily shorted stocks tend to underperform, with squeeze risk. A caution flag on longs more than a short signal | Mood |
| Implied vs. realized volatility | Whether options are rich or cheap | Days to months | Implied usually runs above realized, so option buyers pay a premium on average | Options |
| News and event classification | Guidance changes, management exits, M&A, regulatory actions | Minutes to weeks | The most direct driver of large single-stock moves; the edge is speed and breadth of reading, not prediction | News |
| Regime | Rates, credit spreads, volatility level | Months | Does not pick stocks; changes how much risk to take and which factors work | Macro |

**What has decayed or does not work**

- **Published anomalies in general.** Returns fell 26% out of sample and 58% after publication across 97 predictors ([McLean and Pontiff](https://doi.org/10.1111/jofi.12365)). Assume any signal you read about is half as good as the paper says.
- **Copying Congress.** Stocks bought by senators slightly underperformed peers from 2012 to early 2020 ([NBER w26975](https://www.nber.org/papers/w26975)), and a 2026 study of all members through 2023 found their portfolios underperform or match the market ([NBER w35041](https://www.nber.org/papers/w35041)).
- **Raw social sentiment and chart patterns.** No reliable evidence at your horizon. Sentiment is useful as a crowding gauge only.
- **Asking an LLM to predict the price.** Models recall past outcomes rather than forecast them, and instructions to ignore that knowledge do not work ([Lopez-Lira, Tang, Zhu](https://arxiv.org/abs/2504.14765)).

The practical conclusion: require agreement across independent families (trend, fundamentals, flows, sentiment) before a name becomes a candidate, and let news act as the trigger or the veto.

## Real-time news feed, for free

A small always-on Python listener collects headlines from free feeds and wakes the news agent only when something material lands. Claude never sits polling; that is what keeps this inside a cheap plan.

| Source | Free route | What you get | Trust tier |
| --- | --- | --- | --- |
| SEC 8-K and other filings | EDGAR's public feeds | The primary document, minutes after filing | 1: primary |
| Company press releases | Wire-service RSS (GlobeNewswire, PR Newswire, Business Wire) | Earnings, guidance, deals, executive changes in the company's own words | 1: primary |
| Fed and government releases | Agency RSS feeds | Rate decisions, data releases | 1: primary |
| Real-time market newswire | [Alpaca news stream](https://docs.alpaca.markets/docs/streaming-real-time-news) (Benzinga content over WebSocket, history back to 2015) | Push headlines tagged by ticker | 2: professional press |
| Per-company news | [Finnhub](https://finnhub.io/pricing) free key, 60 calls a minute | Polled company news; its push news stream is a paid feature | 2 |
| WSJ | Dow Jones public RSS, e.g. `feeds.content.dowjones.io/public/rss/RSSMarketsMain` | Headline, one-sentence summary and link; articles stay behind the paywall | 2 |
| MarketWatch | Dow Jones public RSS | Same shape as WSJ | 2 |
| NBC / CNBC | Their public section RSS feeds | Headline, summary, link | 2 |
| Watcher Guru | No official feed found; it publishes on X and a public Telegram channel | Fast one-line alerts, often before confirmation | 3: unverified alert |

**Three things to know before building it**

- **Headlines are free; articles are not.** The WSJ feeds are for personal, non-commercial use and carry a headline and summary only. Build on headlines and summaries, link out to read, and do not scrape paywalled text. For a personal research tool that is enough: the headline plus the primary filing usually carries the fact.
- **Watcher Guru is a tip line, not a source.** It reposts and compresses other outlets' reporting. Read it through an open-source Telegram-to-RSS bridge such as [tgfeed](https://pkg.go.dev/github.com/nDmitry/tgfeed) run locally (X's API costs money), tag everything from it as tier 3, and require a tier 1 or 2 confirmation before any thesis changes.
- **You will not be first.** By the time a headline reaches a free feed, fast traders have acted. That does not matter at a weeks-to-months horizon. The agent's job is to judge whether the move fits the facts and whether an open thesis just broke.

**How the listener works**

1. Poll each RSS feed every one to two minutes and hold the WebSocket open; store every item in the database with source, tier and timestamp.
2. De-duplicate, since one story arrives from five feeds.
3. Match tickers by rule: the feed's own tags first, then a company-name and alias table built from EDGAR.
4. Score locally with FinBERT, a free finance sentiment model, and a keyword list for event types. No paid model yet.
5. Escalate to the news agent only if the item touches a held or watched ticker and clears a materiality bar, or if several sources report the same event within minutes.
6. Everything else waits for the nightly cycle, where it is summarized in bulk.

In practice most of a day's headlines stop at step 4, so paid model calls are spent only on the few items that matter.

## More sources, reviewed

The list you brought has the right shape (RSS plus GDELT, polled by a small Python script), and it matches the listener above. Several of the entries need a correction before you build on them.

| Source | Verdict | What I found |
| --- | --- | --- |
| GDELT | Add, for macro and geopolitics only | Free, no key, refreshed every 15 minutes. Build on the raw 15-minute export files: the search API is limited to about one request every 5 seconds, and a developer who built on it in August 2026 reported most of his API requests being refused ([write-up](https://jwatte.com/blog/gdelt-open-data-kalev-leetaru/)). It feeds the Macro and Regime agent, not single-stock calls |
| Federal Reserve, SEC EDGAR feeds | Already in the plan | Primary sources; keep them at the top of the trust order |
| State Department, White House feeds | Add at low priority | Sanctions and executive orders matter for specific sectors. I did not verify the current feed addresses |
| Yahoo Finance | Add, per ticker | The address in your list (`https://yahoo.com`) is not a feed. The working one is `https://feeds.finance.yahoo.com/rss/2.0/headline?s=AAPL,MSFT,NVDA`, up to 20 recent stories per symbol. Yahoo's general finance news feeds have returned errors since October 6, 2026 ([Feeder](https://feeder.co/knowledge-base/rss-content/yahoo-news-rss-feeds/)) |
| CNBC, MarketWatch | Already in the plan |  |
| Seeking Alpha | Optional | Mostly opinion and analysis, so tag it as commentary, not news. I did not verify its feeds |
| Finnhub | Already in the plan | 60 calls a minute on the free key |
| Alpha Vantage news and sentiment | Nightly batch only | The free key allows about 25 requests a day in total, so it cannot poll. One daily pull for the watchlist is the most it can do |
| NewsAPI | Skip | The free plan delays articles 24 hours and is for development and testing only ([pricing](https://newsapi.org/pricing)) |
| GNews | Skip | Roughly a 12-hour delay on the free plan |

The Yahoo per-ticker feed is the best addition here: one request covers the whole watchlist, with stories already tagged by symbol.

## Browser access and X

Give the news agent a browser for on-demand digging, not as its news feed, and leave X out at the start. Both are possible; neither is the cheap way to get headlines.

**Playwright MCP**

It is free and open source (Microsoft, Apache 2.0) and installs with one line:

```bash
claude mcp add playwright npx @playwright/mcp@latest
```

| Good for | Bad for |
| --- | --- |
| Reading a company's investor-relations page or a press release that no feed carries | Polling news sites all day: every page costs thousands of tokens, where an RSS item costs almost none |
| Checking a primary source the agent was pointed to | Paywalled sites: it cannot get past them, and logging in to scrape breaks their terms |
| A one-off look at a page during a deep dive | Speed: a browser round trip takes seconds to minutes per page |

Two safety rules if you add it. Only the News Researcher gets browser tools, and that agent gets no Robinhood tools, because a web page can contain text written to manipulate an AI reader. And the agent treats page content as information to weigh, never as instructions.

**X**

X's API has no free tier for new developers. It is pay-per-use, and X lists reading a post at $0.005 ([pricing](https://docs.x.com/x-api/getting-started/pricing)).

| Setup | Posts read a day | Rough monthly cost |
| --- | --- | --- |
| 5 accounts, about 20 posts each | 100 | $15 |
| 30 accounts, about 40 posts each | 1,200 | $180 |

Driving a logged-in X session through a browser to avoid the fee is automated scraping, which risks the account, so it is not in the plan.

Recommendation: start with none. The Telegram bridge already covers Watcher Guru, the wire feeds cover the facts, and X posts are tier 3 anyway. If after a month you can name a handful of accounts that beat your feeds, add them with a hard monthly spending cap.

## How the news agent learns impact and explains why

The agent does not get retrained. It learns the way an analyst does: it writes down a prediction before the outcome, a script measures what actually happened, and the graded history is fed back into its next call.

There is evidence the approach has something to it. In one study, an LLM's good/bad/irrelevant rating of headlines correlated with next-day returns and beat older sentiment methods, most strongly in small stocks and on bad news ([Lopez-Lira and Tang](https://arxiv.org/abs/2304.07619)). The same paper expects the effect to shrink as more people use these models, and the memorization problem above means only your own forward record counts as proof.

**The loop**

1. **Classify.** Each material headline becomes a structured event: tickers, event type from a fixed list (earnings, guidance, management change, M&A, regulatory, product, legal, macro, analyst action, capital raise), and source tier.
2. **Map who is affected.** A relationship table links each company to its main customers, suppliers, competitors and sector ETF, built from 10-K disclosures. This is how one headline reaches second-order names: on Monday, Nvidia's news also moved Oracle, TSMC and the Nasdaq 100.
3. **Look up the base rate.** A script retrieves how this event type has moved stocks before: the typical first-day move and whether it tended to continue or reverse over 5 and 20 days.
4. **Retrieve similar cases.** An embedding search pulls the five most similar past events and the agent's own graded calls on them.
5. **Predict and explain.** The agent writes a prediction card and it is saved with a timestamp before the outcome is known.
6. **Measure.** After 1, 5 and 20 trading days, a script computes the abnormal return: the stock's move minus what its market and sector exposure would explain.
7. **Grade and record.** The Scorekeeper marks direction and size right or wrong, and the agent appends one lesson to that event type's playbook file. The playbook is loaded into every future call of that type.

**The prediction card (what "explain why" means)**

| Field | Question it answers |
| --- | --- |
| Fact | What actually changed, in one sentence, with the source and tier |
| Channel | Which driver it hits: revenue, margins, the valuation multiple, or risk of something breaking |
| Surprise | How this compares with what was already expected. A strong quarter that was expected moves nothing; Nvidia fell after doubling revenue because the worry was elsewhere |
| Direction and size | Up, down or neutral, and a rough magnitude band |
| Horizon | Whether the effect is a one-day repricing or a lasting change to the thesis |
| Spillover | Which related names move, and in which direction |
| Falsifier | What observation would prove this reading wrong |
| Confidence | Low, medium or high, with the base rate it rests on |

**What keeps it honest**

- Scripts compute every return. The agent never judges its own accuracy.
- Base rates can be built from old price history, because that is arithmetic. The agent's skill can only be graded on events after its training cutoff.
- Calibration is tracked: when the agent says "high confidence", the scorecard shows how often that was right.
- A playbook entry needs several graded events behind it. One lucky call is not a lesson.

Expect the first two or three months to produce a thin record. The system gets more useful as the event log grows, which is a reason to start the listener and the log early, before most of the agents exist.

## Following big traders, legally

The Smart Money Tracker reads public disclosures only. Trading on material non-public information is illegal, and an agent cannot find it anyway; what it can do is read the legal footprints faster and more consistently than you can.

| Source | Who files | Delay | How to use it |
| --- | --- | --- | --- |
| Form 4 | Officers, directors, 10% holders | 2 business days | The best of the group. Flag open-market buys, several insiders buying in the same window, and buys that break a person's usual calendar pattern. Ignore option exercises, gifts, and sales under pre-set 10b5-1 plans |
| Schedule 13D | Anyone crossing 5% with activist intent | About 5 business days | An activist stake is a catalyst in itself. Read the stated purpose |
| Schedule 13G | Passive holders above 5% | Longer, varies by filer | Context on ownership; rarely a trigger |
| Form 13F | Managers with over $100M in US equities | Up to 45 days after quarter end | Long positions only; shorts and most hedges are invisible. Useful for new high-conviction positions at slow-turnover funds, weak for fast traders |
| Congressional disclosures | Members of Congress | Up to 45 days | Track for interest, but the evidence above says it has not beaten the market |
| Unusual options activity | Anonymous | Same day | Noisy. Large trades are often hedges, and you cannot see the other leg. A reason to look, never a reason to act |

All SEC filings are free through EDGAR's API, so this agent costs nothing in data. The 13F evidence is mixed: some studies find copying top holdings works over long periods, but picking which funds will stay good is the hard part ([Wharton summary](https://finance.wharton.upenn.edu/~mrrobert/resources/Analytics/2022-blp-phase3-slides.pdf)).

Build the insider classifier first. Following the Cohen, Malloy and Pomorski method, label an insider "routine" if they traded in the same calendar month in each of the past three years, and "opportunistic" otherwise. Only opportunistic buys feed the composite score.

## Strategy playbook

The system runs three sleeves, each with its own entry logic, and one set of risk rules across all of them. Holding periods are weeks to months; nothing here depends on intraday execution.

**Longs (core sleeve).** A candidate needs positive trend, improving fundamentals or revisions, no red flag from short interest or insider selling, and a named catalyst or a reason the market is mispricing it. Entry is staged, not all at once. Exit when the invalidation level is hit, the thesis facts change, or the time horizon expires without progress.

**Shorts (smaller sleeve).** Shorts are harder: losses are unbounded, borrow costs money, and crowded shorts squeeze. The system should require more evidence for a short than a long: deteriorating fundamentals, negative revisions, a broken trend, and a catalyst. Avoid names where short interest is already extreme. Check what your Robinhood account type actually permits; where shorting is unavailable or unattractive, a long put expresses the same view with a capped loss.

**Options (opportunistic sleeve).** Only on top of an existing thesis, only defined-risk structures, and only after the Options Strategist checks whether implied volatility is high or low relative to the stock's own history.

| Situation | Structure the agent may propose | Why |
| --- | --- | --- |
| Bullish, implied volatility low | Long call or call debit spread, 3+ months out | Cheap leverage with a capped loss |
| Bullish, implied volatility high | Call debit spread or cash-secured put | Selling some premium offsets expensive options |
| Bearish | Long put or put debit spread | Capped loss, no borrow |
| Hold a long through a risky event | Protective put or collar | Insurance on a position you want to keep |

The agent never proposes naked short options.

**Risk rules (a config file the Risk Manager enforces; you set the numbers)**

| Limit | Field | Purpose |
| --- | --- | --- |
| Maximum size of one position | `max_position_pct` | No single thesis can sink the account |
| Maximum loss per thesis | `max_risk_per_trade_pct` | Size is derived from distance to the invalidation level |
| Sector and theme cap | `max_sector_pct` | Five AI-chip longs are one bet, not five |
| Gross and net exposure | `max_gross_pct`, `net_range` | Controls leverage and long/short balance |
| Total options premium at risk | `max_options_premium_pct` | Long options can go to zero |
| Earnings and event blackout | `event_rule` | Decide in advance whether to hold through earnings |
| Drawdown circuit breaker | `drawdown_halt_pct` | Past this, no new theses until you review |
| Correlation check | `max_pairwise_corr` | Flags positions that move together |

The Nvidia episode is the reason for the position and theme caps: a stock can gap 20% or 30% on news that no model saw coming, and the only defense is size.

## Data sources and costs

The system can run on free data alone; the one feed worth paying for later is options, and the student-budget stack below skips it. Free-tier limits below come from 2026 comparison articles, not the vendors' own pages, and change often; confirm before building around one.

| Need | Start with | Free tier | Notes |
| --- | --- | --- | --- |
| Filings, insider trades, 13F, XBRL financials | SEC EDGAR API | Free, no key | The source of record. Requires a descriptive User-Agent and polite rate limiting |
| Macro series | FRED API | Free with key | Rates, yield curve, credit spreads, inflation |
| Daily prices | yfinance for prototyping; Tiingo or EODHD for clean adjusted history | yfinance is unofficial and breaks; EODHD about 20 calls a day | Backtests need split- and dividend-adjusted prices and delisted names |
| Fundamentals and estimates | Finnhub, Financial Modeling Prep, or Alpha Vantage | Alpha Vantage about 25 requests a day | Estimate revisions are usually a paid field |
| News | Finnhub company news, plus EDGAR 8-K feed and web search | Varies | 8-Ks are the primary source; news APIs add speed |
| Options chains and implied volatility | Massive (formerly Polygon.io) or Tradier | Limited | The one place a paid plan is likely needed |
| Congressional trades | House and Senate disclosure sites, or Quiver Quantitative | Raw sites are free | Low priority given the evidence |
| Your positions | Robinhood MCP (read-only) or CSV export | Free | Next section |

Several of these vendors now publish their own MCP servers (Alpha Vantage, EODHD, Twelve Data, FRED among them, per a [2026 roundup](https://geekflare.com/guides/best-financial-data-mcp-servers/)). Use them for ad hoc questions in a session. For the scheduled pipeline, plain Python pulling into a local database is cheaper, faster and reproducible.

Keep the vendor layer thin. IEX Cloud, once a standard choice, shut down in August 2024; one adapter file per vendor means a swap costs an afternoon.

The other running cost is model usage. A nightly cycle of a dozen subagents over a 50-name watchlist is real token spend; put cheap models on the extraction agents and the strongest model only on the orchestrator, debaters and Risk Manager.

## The student-budget stack

The whole system can run for about $20 a month: a Claude Pro subscription, which is the cheapest plan that includes Claude Code. Everything else below is free or open source. Plan prices come from third-party 2026 pricing guides and the [Claude support article](https://support.claude.com/en/articles/11145838); confirm on the pricing page.

| Layer | Tool | Cost and license | Role |
| --- | --- | --- | --- |
| Agents | Claude Code on Pro | About $20 a month; not on the free plan | Orchestrator and subagents |
| Bulk text scoring | FinBERT (`ProsusAI/finbert`) | Free, Apache 2.0, runs on a laptop CPU | First-pass sentiment on every headline |
| Optional local model | Ollama with a small open model | Free; needs spare RAM | Cheap classification if FinBERT is too coarse |
| Database | DuckDB and Parquet files | Free, open source | Prices, filings, events, theses |
| Feed collection | `feedparser`, `websockets` | Free, open source | The news listener |
| Filings and insider data | SEC EDGAR | Free, no key | Primary source for fundamentals and Form 4 |
| Macro | FRED | Free key | Regime inputs |
| Prices | yfinance to start; Alpaca or Finnhub free keys | Free; yfinance is unofficial | Daily bars for factors and event studies |
| One wrapper for many sources | OpenBB's open-source data platform | Free for individuals | Saves writing a client per vendor |
| Statistics and event studies | pandas, statsmodels | Free, open source | Abnormal returns, base rates |
| Backtesting | vectorbt (open edition) or backtrader | Free, open source | Testing the scripted signals |
| Similar-event search | sentence-transformers with DuckDB's vector extension | Free, open source, local | Finding past events like today's |
| Dashboard | Streamlit | Free, Apache 2.0 | The local dashboard |
| Scheduling | cron or launchd | Built in | Nightly and listener jobs |

**Where the budget forces a choice**

- **Options data.** Skip the paid feed. Free delayed chains are enough to judge whether implied volatility is high or low for a multi-week trade. Build the Options Strategist last.
- **Estimate revisions.** Usually a paid field. Start without it and lean on reported results from EDGAR.
- **Usage limits.** Pro has a five-hour session limit and a weekly limit, and the strongest models draw them down fastest. A dozen subagents across 50 tickers nightly will hit them. Start with 15 to 20 tickers, run evidence agents on the small model, and cap deep dives per day.
- **Unattended runs.** If an `ANTHROPIC_API_KEY` environment variable is set, Claude Code bills that key at API rates instead of using the subscription. Leave it unset on the machine that runs the nightly job.

**Open-source projects worth reading before writing code.** TradingAgents (the multi-agent debate design), FinGPT and FinRobot (finance agent tooling), and NewsLens, a small repo that scored about 155,000 articles with FinBERT on a CPU in roughly two hours using Finnhub and yfinance ([GitHub](https://github.com/Marin-X/NewsLens)). Read them for patterns; their backtests carry the look-ahead problem described under Validation.

## What the agents run on

Every agent turn is a model call, and on a Pro subscription those calls draw down your usage limits instead of billing per token. The way to stay inside the limits is to keep Claude for judgment and push everything mechanical to scripts and a free local model.

**What uses Claude and what does not**

| Work | Runs on | Draws Claude usage |
| --- | --- | --- |
| News listener, de-duplication, ticker matching | Python | No |
| First-pass sentiment on every headline | FinBERT, locally | No |
| Factor scores, event studies, risk math, backtests | Python | No |
| Price feeds, charts, dashboard | Python | No |
| Event classification and routine summaries | Local open model through Ollama | No |
| Orchestrator, fundamental analysis, bull and bear debate, risk decision, prediction cards | Claude | Yes |

When you hit a Pro limit, work pauses until the window resets, unless paid extra usage is switched on for your account. One 2026 pricing guide warns that a subscription can roll into pay-per-token usage once limits are reached, so check that setting before any unattended run, and keep API keys off the machine.

**Free and cheap model options**

| Option | Cost | How it connects | Good for | Limits |
| --- | --- | --- | --- | --- |
| Local open model (Qwen and others) through Ollama | Free | Ollama speaks the same API format as Claude since January 2026, so Claude Code can point at it with two environment variables | Classifying, extracting, summarizing headlines | Bounded by your laptop's memory; small models are slower and noticeably weaker at long multi-step tool use |
| Qwen Code, Alibaba's terminal agent | Tool is free and open source | Its own CLI | Same as above, with your own model | Its free hosted tier ended April 15, 2026; you now bring a key or a local model |
| Open models on a pay-per-token host | Small, usage-based | An API key | Mid-weight jobs your laptop cannot run | Not free; I did not price specific hosts |
| Claude Pro | About $20 a month | Subscription login | The reasoning that decides a thesis | Session and weekly limits |

Pointing Claude Code at Ollama looks like this ([Ollama docs](https://docs.ollama.com/integrations/claude-code)):

```bash
export ANTHROPIC_AUTH_TOKEN=ollama
export ANTHROPIC_BASE_URL=http://localhost:11434
claude --model qwen3-coder
```

Those variables switch the whole session to the local model, so do not set them globally. I did not find a documented way to mix providers per subagent inside one session, so plan on two lanes:

1. **Free lane.** Python scripts call Ollama directly for the bulk jobs and write results to the database. No Claude Code involved.
2. **Claude lane.** The orchestrator session runs on your subscription and reads what the free lane produced.

**Recommendation.** Do not move the orchestrator, the debate, or the Risk Manager to a free model to save money. Their reasoning is the product, and a weaker model there produces confident, wrong theses. Cut cost by shrinking how often Claude runs: a nightly cycle on 15 to 20 tickers, deep dives only on names that pass the scripted screen, and event interrupts only for held or watched names. Log the cost estimate from each run for two weeks, then decide whether Pro is enough.

## Real-time prices and charts

A free Alpaca account covers live prices for a 30-name watchlist, and agents should receive charts as numbers, with pictures reserved for you on the dashboard.

**Price feeds**

| Source | What you get free | Catch |
| --- | --- | --- |
| [Alpaca Basic plan](https://docs.alpaca.markets/docs/about-market-data-api) | Real-time trades, quotes and minute bars over WebSocket for up to 30 symbols; history since 2016; an indicative options feed | Real-time data is from one exchange (IEX), so prices are accurate for liquid stocks but volume is partial; the full consolidated feed is delayed 15 minutes on the free plan |
| Finnhub free key | Real-time US quotes; WebSocket for about 50 symbols | Symbol cap; some endpoints paid |
| Robinhood MCP | Quotes for anything, through the market data tools | Each call is an agent tool call; use it for spot checks, not streaming |
| yfinance | Long daily history | Unofficial and delayed; fine for backtests and factors |

At a weeks-to-months horizon the agents do not need tick data. Live prices matter in three places: the dashboard, alerts when a position nears its invalidation level, and measuring the first-hour reaction to a news event.

**Giving agents price access**

Build one small local MCP server (Python, a few dozen lines with the MCP SDK) that reads from the database and the live feed, and give every agent the same tools:

- `get_quote(ticker)`: last price, day change, time of quote
- `get_bars(ticker, timeframe, lookback)`: price history as a table
- `chart_summary(ticker)`: trend direction, 50- and 200-day averages, distance from the 52-week high and low, volume against its average, recent gaps, nearest support and resistance levels
- `get_events(ticker)`: earnings dates, insider trades and news events on the same timeline

One source of numbers means the bull, the bear and the Risk Manager argue from identical data.

**Charts**

- **For you:** TradingView's Lightweight Charts library is free and open source (Apache 2.0) and gives the dashboard proper interactive candlesticks with event markers. Plotly inside Streamlit is the simpler first version.
- **For agents:** `chart_summary` instead of an image. A model reads a table of levels more reliably and far more cheaply than it reads a picture of a chart. When a visual check is useful, a script can save a PNG and Claude can look at it on request.

Chart patterns are context for timing an entry, not a signal on their own; the evidence section above still applies.

## Robinhood: read-only connection

Use Robinhood's official MCP server for reading, and stack three independent blocks so no order can be placed even if an agent tries.

**What Robinhood offers.** Per its [support article](https://robinhood.com/us/en/support/articles/onboarding-an-external-agent/), a connected agent gets read access to all your Robinhood accounts (positions, balances, transactions and order history, including account numbers) and can place trades only in a dedicated Agentic account, using only money you deposit there. Tool groups cover accounts and portfolio, watchlists, market data, equities, options and crypto. Setup in Claude Code is one line:

```bash
claude mcp add robinhood-trading --transport http https://agent.robinhood.com/mcp/trading
```

then `/mcp` inside Claude Code to authenticate.

**The catch.** There is no documented read-only switch. Authentication prompts you to open the Agentic account, and Robinhood states that an agent told to act without approval can trade without confirming with you. So read-only has to be enforced on your side.

**Three blocks, any one of which is sufficient**

1. **No money.** Never fund the Agentic account. With a zero balance there is nothing to trade with, and your main account is read-only to the agent by Robinhood's design.
2. **Permission deny rules.** After connecting, list the server's tools with `/mcp` and add every order-placing and order-cancelling tool to `permissions.deny` in `.claude/settings.json`. Deny rules apply to the main session and every subagent.
3. **Tool allowlists.** Only the Risk Manager and Scorekeeper get any Robinhood tools at all, and their `tools:` line lists the specific read tools by name. Every other agent has no Robinhood access.

Add a `PreToolUse` hook that rejects any tool call whose name contains `order` as a fourth, belt-and-braces check, and log every Robinhood call to a file.

**Alternatives**

| Option | Read access | Can trade | Verdict |
| --- | --- | --- | --- |
| Official Robinhood MCP, blocked as above | All accounts, live | Only a funded Agentic account | Recommended |
| Manual CSV or statement export | Snapshot, as fresh as your last export | No, nothing is connected | Safest; fine if a weekly refresh is enough |
| Unofficial libraries (robin\_stocks and wrappers) | Yes | Many expose trading on your main account | Avoid: they need your login, are unsupported, and can break or put the account at risk |

Two things to know before connecting. Your account data, including account numbers, flows through the model provider; Robinhood's disclosures put that risk on you. And I could not confirm the exact tool names from the public article, so step 2 depends on what `/mcp` shows you.

## Building it in Claude Code

Everything lives in one local project folder: agents are Markdown files, the math is Python, state is a local database, and the terminal is the only interface you need. Install and sign-in steps are in the [Claude Code docs](https://code.claude.com/docs/en/sub-agents); the rest is below.

**Subagents, not agent teams, for the core.** Claude Code has two ways to split work. Subagents run inside one session and report back to the parent, which is exactly the orchestrator pattern. [Agent teams](https://code.claude.com/docs/en/agent-teams) are separate sessions that message each other, but they are experimental, off by default, and have known limits around resuming and shutdown. Use subagents for the pipeline; consider a team later for the bull and bear debate, where direct back-and-forth helps.

**Repo layout**

```
trading-desk/
  CLAUDE.md                  # house rules every agent inherits
  .mcp.json                  # robinhood-trading, optional data MCPs
  .claude/
    settings.json            # default agent, permissions.deny, hooks
    agents/
      portfolio-manager.md   # the orchestrator
      news-researcher.md
      fundamental-analyst.md
      quant-strategist.md
      mood-reader.md
      smart-money.md
      macro-regime.md
      options-strategist.md
      bull.md
      bear.md
      risk-manager.md
      scorekeeper.md
    commands/
      daily-cycle.md         # /daily-cycle
      weekly-cycle.md
      deep-dive.md           # /deep-dive NVDA
  pipeline/                  # Python: no LLM calls in here
    ingest/                  # one adapter per data vendor
    factors/                 # momentum, quality, revisions, insider classifier
    risk/                    # sizing, exposure, correlation
    backtest/
  config/
    universe.yaml            # tickers to cover
    limits.yaml              # the risk rules
  data/desk.duckdb           # prices, filings, signals, theses
  signals/  debates/  theses/  journal/
  dashboard/app.py
  logs/
```

**A subagent file.** The frontmatter fields are from the docs: `tools` is an allowlist, `disallowedTools` a denylist, `model` takes an alias or full ID, and the body is the system prompt.

```markdown
---
name: risk-manager
description: Checks every draft thesis against limits.yaml and live positions. Use after a thesis is drafted and before it is published.
tools: Read, Grep, Glob, Bash, mcp__robinhood-trading__<read tools by name>
disallowedTools: Write, Edit, Agent
model: opus
---
You are the risk manager for a personal research desk. You approve, resize, or veto.
Run pipeline/risk/check.py for every number; never estimate exposure yourself.
A thesis with no invalidation level or time horizon is an automatic veto.
You have read-only access to positions. You never place, modify, or cancel orders.
Output JSON matching schemas/risk_decision.json.
```

**The orchestrator.** Limit which subagents it may spawn with `Agent(...)` in its `tools` line, and make it the project default so every session starts as the portfolio manager:

```json
{
  "agent": "portfolio-manager",
  "permissions": {
    "deny": ["mcp__robinhood-trading__<each order tool>"]
  }
}
```

Subagents can nest up to three levels by default; removing `Agent` from the evidence agents' tools keeps the tree flat and the cost predictable.

**CLAUDE.md house rules.** Short and absolute: this system never places orders; every number comes from a script or a cited source; every thesis needs an invalidation level; state your confidence; write JSON to the agreed schema.

**Running it**

- Interactive: `cd trading-desk && claude`, then `/daily-cycle` or `/deep-dive NVDA`.
- Scheduled: a cron or launchd job runs the Python ingest, then calls Claude Code non-interactively, for example `claude -p "/daily-cycle" --permission-mode dontAsk --permission-prompts none --output-format json`. In `dontAsk` mode anything not explicitly allowed is denied, which is what you want unattended. `--max-budget-usd` caps the spend per run.
- The JSON output includes `total_cost_usd`, so log it and chart cost per cycle on the dashboard.

**Hooks worth adding.** A `PreToolUse` hook that blocks any Robinhood tool with "order" in its name, and a `PostToolUse` hook that appends every tool call to `logs/audit.jsonl`.

## The dashboard

Start with Streamlit reading the same DuckDB file the pipeline writes: it is one Python file, runs on localhost, and Claude Code can build and extend it for you. Move to a React front end only if you outgrow it.

| Page | Shows | Question it answers |
| --- | --- | --- |
| Today | New and changed thesis cards, alerts on open theses, material news on held names | What needs my attention? |
| Thesis board | Every open thesis: direction, entry, invalidation, target, days open, distance to invalidation | What do I believe and is it still true? |
| Ticker deep dive | All agent scores for one name, the bull and bear pages side by side, price with insider and earnings events marked | Why does the desk think this? |
| Portfolio and risk | Live Robinhood positions against each limit, sector and theme exposure, correlation heat map | Am I inside my own rules? |
| Smart money | Recent opportunistic insider buys, new 13D stakes, notable 13F changes | Who is doing what, legally and in public? |
| Regime | Rates, curve, credit spreads, volatility, breadth, and the regime label | How much risk does the backdrop support? |
| Scorecard | Hit rate, average gain and loss, and return vs. SPY by agent and by signal family | Is any of this working? |
| Ops | Last run time, data freshness per source, cost per cycle, failed jobs | Is the machine healthy? |

Every card links to its evidence files. If you cannot click from a recommendation to the facts behind it, the system is asking for trust it has not earned.

## Validation

Backtest the scripts, forward-test the agents, and risk no money on either until the scorecard has months of out-of-sample history.

- **Deterministic signals can be backtested.** Momentum, quality, the insider classifier and the composite score are plain code, so test them on history with point-in-time data, delisted stocks included, realistic costs, and a held-out period you look at once. Halve whatever the backtest says, per the decay evidence.
- **LLM judgments cannot.** Any test on dates before the model's training cutoff is contaminated: the model has read how those stocks moved, and masking names or telling it to forget does not help. A 2026 paper calls this parametric look-ahead bias and shows correcting it cut in-sample returns by up to 67% ([Li, Wang, Ma](https://arxiv.org/abs/2605.24564)).
- **So the agent layer gets a paper portfolio.** Every published thesis is logged with timestamp, entry, invalidation and target, then marked to market daily against SPY and a sector benchmark. Nothing is edited after the fact.
- **Grade the parts, not just the whole.** The Scorekeeper attributes results to each agent and signal family. An agent that adds nothing after three months is cut or rewritten.
- **Set the bar in advance.** Decide now what result over what period would justify trusting it with real size, and what result means shutting it down.

## Phased build plan

Seven phases, each ending in something that runs. The time estimates assume evenings and weekends alongside school.

| Phase | Build | Done when | Rough time |
| --- | --- | --- | --- |
| 0. Foundation | Repo, `CLAUDE.md`, DuckDB schema, universe of 15 to 20 tickers to start, EDGAR and price ingest, the news listener and the event log | `python -m pipeline.ingest` fills the database nightly | 1 week |
| 1. Deterministic core | Factor scripts, insider classifier, composite score, backtest harness | A ranked list prints from code alone, with a backtest report | 2 weeks |
| 2. First agents | News Researcher, Fundamental Analyst, Quant Strategist, orchestrator, `/deep-dive` command | `/deep-dive TICKER` returns a sourced one-page brief | 2 weeks |
| 3. Debate and risk | Bull, Bear, Risk Manager, limits file, thesis cards, Robinhood read-only with all blocks in place | `/daily-cycle` produces approved or vetoed cards against real positions | 2 weeks |
| 4. Dashboard and scoring | Streamlit pages, Scorekeeper, paper portfolio, cost logging | You open one page each evening instead of the terminal | 2 weeks |
| 5. Remaining agents and automation | Mood Reader, Smart Money, Macro, Options Strategist, cron schedule, event interrupts | The cycle runs unattended and alerts you | 2 to 3 weeks |
| 6. Paper-trade and prune | Run it, grade it, cut what does not help | Three or more months of scorecard history | Ongoing |

The first Claude Code prompt, once the folder exists: "Read this plan. Build phase 0: the repo layout, the DuckDB schema, and an EDGAR ingest for Form 4 and 10-Q filings for the tickers in config/universe.yaml. Write tests."

## Open decisions

- [ ] Universe: which 15 to 20 tickers or which sectors to cover first
- [ ] The numbers in `limits.yaml`: position cap, risk per thesis, sector cap, drawdown halt
- [ ] Robinhood: official MCP with blocks, or CSV export only
- [ ] Whether your Robinhood account permits short selling and which options level it has
- [ ] Monthly budget for data (options feed) and for model usage
- [ ] Mac or Windows, which decides launchd vs. Task Scheduler for the nightly run
- [ ] The pass/fail bar for the paper-trading period

* [ ] Which news sources to wire first, and whether Watcher Guru alerts are worth the noise
* [ ] Whether you already pay for Claude Pro, and whether $20 a month is the ceiling
* [ ] Whether your laptop can stay on for the listener, or it only runs when you are at the desk

- [ ] How much memory your laptop has, which decides which local model it can run
- [ ] Whether to add the browser to the News Researcher now or after the feeds are working

## Sources

- [Robinhood: Onboarding an external agent](https://robinhood.com/us/en/support/articles/onboarding-an-external-agent/)
- [Claude Code: subagents](https://code.claude.com/docs/en/sub-agents), [agent teams](https://code.claude.com/docs/en/agent-teams), [running programmatically](https://code.claude.com/docs/en/headless)
- [TradingAgents: Multi-Agents LLM Financial Trading Framework](https://arxiv.org/abs/2412.20138)
- [Profit Mirage: Revisiting Information Leakage in LLM-based Financial Agents](https://arxiv.org/abs/2510.07920)
- [Mitigating Look-Ahead Bias in Financial Backtesting with LLMs](https://arxiv.org/abs/2605.24564)
- [The Memorization Problem: Can We Trust LLMs' Economic Forecasts?](https://arxiv.org/abs/2504.14765)
- [McLean and Pontiff, Does Academic Research Destroy Stock Return Predictability?](https://doi.org/10.1111/jofi.12365)
- [Cohen, Malloy, Pomorski, Decoding Inside Information](https://www.nber.org/papers/w16454)
- [Belmont et al., Senators as Feckless as the Rest of Us at Stock Picking](https://www.nber.org/papers/w26975)
- [Chen and Sacerdote, Capital in the Capitol](https://www.nber.org/papers/w35041)
- [UCLA Anderson Review on post-earnings drift](https://anderson-review.ucla.edu/is-post-earnings-announcement-drift-a-thing-again)
- [CNBC live market updates, Nov 23 to 24, 2026](https://www.cnbc.com/2026/11/23/stock-market-today-live-updates.html) and [Admiral Markets on the Nvidia move](https://admiralmarkets.com/analytics/traders-blog/why-is-nvidia-stock-up-jensen-huang-reinstated-ceo)

* [Alpaca: real-time news stream](https://docs.alpaca.markets/docs/streaming-real-time-news) and [market data plans](https://docs.alpaca.markets/docs/about-market-data-api)
* [Finnhub pricing](https://finnhub.io/pricing)
* [Feeder: Wall Street Journal RSS feeds](https://feeder.co/knowledge-base/rss-content/wall-street-journal-rss-feeds/)
* [Lopez-Lira and Tang, Can ChatGPT Forecast Stock Price Movements?](https://arxiv.org/abs/2304.07619)
* [OpenBB Open Data Platform](https://github.com/OpenBB-finance/OpenBB)
* [Using Claude Code with your Pro or Max plan](https://support.claude.com/en/articles/11145838)

- [J.A. Watte on building with GDELT](https://jwatte.com/blog/gdelt-open-data-kalev-leetaru/)
- [Feeder: Yahoo News and Finance RSS feeds](https://feeder.co/knowledge-base/rss-content/yahoo-news-rss-feeds/)
- [NewsAPI pricing](https://newsapi.org/pricing)
- [X API pricing](https://docs.x.com/x-api/getting-started/pricing)
- [Playwright MCP for Claude Code](https://playwright.dev/mcp/clients/claude-code)
- [Ollama: Claude Code integration](https://docs.ollama.com/integrations/claude-code)
- [Qwen Code README, free tier notice](https://cdn.jsdelivr.net/npm/@qwen-code/qwen-code@0.17.0/README.md)
- [TradingView free charting libraries](https://www.tradingview.com/free-charting-libraries/)

Sources added in the later sections were also read as search summaries.

Most academic and news sources above were read as search summaries, not in full; the Robinhood and Claude Code pages were opened directly.
