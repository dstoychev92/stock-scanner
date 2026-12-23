# Progress

Read this at the start of a session. It is updated at the end of every stage.

## Where we are

| Stage | What | State |
|---|---|---|
| Setup | Repository, `.gitignore`, `CLAUDE.md`, README | Done (2026-12-23) |
| 1 | Price download and cache for the universe | Done (2026-12-23), waiting for the user's approval |
| 2 | Signals, score and a plain results table | Next |
| 3 to 14 | See "Build stages" in the brief | Not started |

Next step: wait for the user's approval of stage 1, then start stage 2 (signals,
buy rating, market conditions chip, plain results table).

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
