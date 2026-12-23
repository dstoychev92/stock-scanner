# Progress

Read this at the start of a session. It is updated at the end of every stage.

## Where we are

| Stage | What | State |
|---|---|---|
| Setup | Repository, `.gitignore`, `CLAUDE.md`, README | Done (2026-12-23) |
| 1 | Price download and cache for the universe | Done and approved (2026-12-23) |
| 2 | Signals, score and a plain results table | In progress: part a (signals) done; b (ratings, scan), c (API, app skeleton), d (main screen) to do |
| 3 to 14 | See "Build stages" in the brief | Not started |

Next step: stage 2 part b (both ratings, market conditions number, daily scan,
scan storage and CLI), then c (FastAPI and React skeleton) and d (main screen).

## Decisions

Answers from the user (2026-12-23):

- Market: US stocks only for now. The user is in Bulgaria and trades through
  Interactive Brokers Ireland, which offers US and European shares; the limit is
  the free data (Finnhub's free plan covers US stocks only). Ticker form,
  currency and trading calendar are kept configurable so European exchanges can
  be added later.
- Holding period: weeks. The brief's 5, 20 and 60 session backtest windows
  stand as written.
- Default universe: S&P 500 + 400 + 600 (preset `sp1500`, 1,502 stocks).
- Python: 3.12, installed through `uv` (Homebrew). The system Python is 3.9 and
  is not used.

Answers from the user during stage 2 (2026-12-23):

- Two timing ratings, both shown and clearly labelled. "All groups" is the
  brief's formula: the weighted average of the six signal groups. "Best entry"
  treats breakout, pullback and momentum as alternative ways to enter: the best
  of the three counts, averaged with trend, volume and relative strength. In
  both, a group's score is the share of its signals that are active. The table
  sorts by "All groups" by default. Stage 3's backtest by rating band decides
  which one to trust.
- UI technology: React + FastAPI, replacing the brief's Streamlit and Plotly.
  The user wants an app-like UI (select, click, panels); Streamlit reruns the
  page on every click and cannot put buttons in table rows. Python keeps all
  calculation and storage behind a thin local API; the screens are a React +
  TypeScript app in `web/` (Vite, Tailwind with shadcn/ui, TanStack Table,
  Lightweight Charts for prices).

Design decisions taken by the lead:

- Two database files. `data/prices.sqlite` is the price cache and can always be
  rebuilt by downloading again. `data/app.sqlite` (from stage 6) will hold the
  history log, portfolio and ledgers, which cannot be rebuilt. Keeping them
  apart means the cache can be deleted without touching the user's records.
- Config: `config/defaults.toml` is committed and holds every setting.
  `config/settings.local.toml` is not committed and overrides single values; the
  settings panel will write it.
- Canonical ticker form is `BRK.B`. Each provider adapter converts to its own
  form (Yahoo: `BRK-B`).
- Prices are stored as Yahoo sends them with `auto_adjust` off: open, high, low
  and close adjusted for splits only, plus the dividend-adjusted close, plus the
  dividends and splits themselves. Stage 2 must derive adjusted open, high and
  low from the ratio `adj_close / close` in one shared function.
- Adjusted prices change backwards after a split or dividend, so an incremental
  cache would go stale. The updater re-requests the last cached session on
  every run and downloads the ticker's whole history again if that session's
  prices changed or a split or dividend appeared.
- The cache refuses bad data rather than storing it: no bar without a close, no
  bar after the target session, no bar after a recent missing session (so the
  gap is asked for again), and no full refetch that is much shorter than the
  history already cached.
- Member lists come from Wikipedia's constituent tables and are committed as
  CSV files in `stock_scanner/resources/universes/`; `universe refresh` updates
  them after sanity checks.
- Pull requests are merged with a merge commit, so the commits of each stage
  stay visible on `main`.

## Stage 1: what was built

Price download and cache. Modules: `config`, `market_calendar`, `universe`,
`universe_refresh`, `prices/provider` (interface), `prices/yfinance_provider`,
`prices/store`, `prices/updater`, `prices/coverage`, `logging_setup`, `cli`. The
module map and commands are in `CLAUDE.md`.

Verified:

- ruff format and check clean; 100 tests pass without network.
- Stage check "a second run downloads only new days": tested, and run against
  the real service. 62 tickers to 17 Dec, repeat: 0 requests. Target moved to
  21 Dec: each request started at the last cached date; 59 tickers got 3 rows
  each and 3 were refetched in full because of a dividend. Repeat: 0 requests.
- Stage check "failures are retried and logged": tested (backoff delays, failed
  tickers in the status table, the report and the log), and seen for real with
  a made-up ticker.
- Full universe for real on 2026-12-23: 1,504 tickers (1,502 stocks, `SPY`,
  `^VIX`), 3,546,421 rows from 2016-12-22, 31 requests, 90 seconds, no
  failures. The cache file is about 270 MB.

## Stage 2a: signals (done)

Modules: `prices/adjust` (the one place where prices are adjusted),
`indicators`, `eligibility` (universe filters), `signals/definitions`,
`signals/rules`, `signals/engine`; command `signals show`.

How the brief's rules were read (change here first if one is wrong):

- "Within the last N sessions" includes today: 3 sessions means t-2 to t.
- T2 also requires SMA50 to be above SMA200 today. M1 and M3 do not require the
  line to still be above after the cross.
- T4, the weekly uptrend: calendar weeks; today's close stands for the current
  week; "rising" compares the 40-week average with its value at the end of the
  completed week 4 weeks earlier.
- B1 compares today's volume with the mean of the previous 20 sessions, today
  left out, and that mean must be above zero. The breakout level is the highest
  close of the previous 50 sessions.
- B3 uses the most recent breakout that is 3 to 15 sessions old. "Came within
  2%" means the lowest low since then is at most 2% above the level; "no close
  more than 2% below" is checked from the day after the breakout.
- P1 and P2: the low is within 2% of the average on either side, on any of the
  last 3 sessions.
- M2: both swing lows must lie within the last 60 sessions.
- V1: equalling the 50-session high counts, but on-balance volume must have
  moved inside the window. V2: no down-day volume with some up-day volume counts.
- R1: ranked among the stocks eligible on that day; ties share the better rank.
- A swing point is only known 5 sessions after its bar; signals use confirmed
  swings only.
- Universe filters use the price the stock really traded at on the day (later
  splits undone) and the money traded. The cached close is adjusted for later
  splits, which would otherwise be look-ahead in the backtest.

Verified: 251 tests pass, including a no-look-ahead test for every signal, the
details and the filters. On the real cache the whole universe over ten years
computes in about 17 seconds (plus 8 to load), peak memory about 800 MB. On
2026-12-21, 1,320 of 1,502 stocks pass the filters and every signal fires for a
plausible share of them. An independent day-by-day reimplementation of the 14
single-ticker rules matched on 7,200 random ticker-days.

Notes for the next parts:

- Signals are not filtered by eligibility (except R1). The rating step must
  combine them with `eligible`.
- The scan date must be the newest date that most tickers share, not the newest
  date in the cache.
- Always load a ticker's history to its newest cached bar and pick past dates
  from the result; loading with an earlier end date loses later splits and
  makes the as-traded price wrong.

## Known issues and notes for later stages

- Yahoo publishes the newest session late. On 2026-12-23 at 13:30 UTC, more
  than 16 hours after the close, the 22 Dec bar still had no close for 1,499 of
  1,504 tickers. The updater skips such bars, reports the tickers as "behind"
  and asks again on the next run. Stage 2 must define the scan date as the
  newest session that the data really covers, not the calendar's latest closed
  session, and the daily run (see "Automatic updates of the list") needs a
  later retry when tickers are behind.
- Some tickers have unusable data at Yahoo. Six index members return a single
  bar (HLX, ITGR, PCRX, DV, HZO, IRDM), MKTX returns two, OGN stops on 10 Dec.
  `prices status` lists them as stale or thin. The universe filter "at least
  250 sessions of history" will drop them in stage 2; stage 2 must also drop
  tickers whose newest bar is older than the scan date.
- Zero-volume bars: about 5,000 rows outside `^VIX`, mostly 2017 to 2021 for a
  few tickers (IVT, SW, FERG and others), from before their current listing.
  The backtest in stage 3 must apply the liquidity filter on each past date so
  these periods are excluded.
- `^VIX` has bars on a few NYSE holidays. Align it to stock sessions when it is
  used.
- A ticker whose refetch is refused (shorter history than the cache) fails on
  every run until its cached rows are removed by hand. There is no command for
  that yet.
- A ticker first downloaded with a truncated history keeps it; nothing asks for
  the full history again later.
- Nasdaq-100 uses ICB sector names and the other lists use GICS. Sectors will
  come from the company profile data in stage 4.
- The Russell 1000 list on Wikipedia lacks six S&P 500 names (ERIE, NXPI, SKYD,
  STX, TEL, VYLR). The preset is kept; it is not the default.
- Yahoo failures are read from yfinance's log messages, because
  `yfinance.download` does not raise per ticker. A new yfinance version could
  change that format; `uv.lock` pins 1.9.0 and a test covers the format.
- `load_many` for the whole universe takes about 7 seconds. Fine for a daily
  run; revisit if the scan or backtest needs it faster.
- No continuous integration yet. The GitHub token on this machine lacks the
  `workflow` scope, which is needed to push a workflow file.
- The GitHub repository is public.
