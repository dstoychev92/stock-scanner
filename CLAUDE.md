# Stock scanner: working rules

`stock-scanner-brief.md` is the specification. Read it in full before changing
anything. `PROGRESS.md` records the stages done, the decisions made and the next
step; read it at the start of a session and update it at the end of every stage.

## Scope

- All project files live in this folder. Do not read, change or create anything
  in sibling folders.
- The app is a research aid. It never connects to a broker and never places
  orders.

## How the work is organised

- Build one stage from the brief's "Build stages" list at a time. After each
  stage: run the checks, summarise what was built and verified, then stop and
  wait for the user's approval.
- The lead session plans, decides, writes task briefs and reviews. Subagents
  write the implementation, tests and checks. Each subagent brief is
  self-contained: goal, relevant section of the brief, files to touch,
  interfaces to respect, acceptance checks.
- Every subagent result is reviewed before it is accepted: read the diff, run
  the tests, compare with the brief.
- If the brief is ambiguous or two parts conflict, ask the user. Do not guess.

## Code standards

- Python 3.11+. Type hints on every function. Docstrings on public functions.
- Formatting and linting with ruff (`ruff format`, `ruff check`). No warnings
  left in committed code.
- pytest tests for every signal, every calculation and every simulation rule.
  A stage is not done until its tests pass.
- One module per responsibility: data access, signals, rating, backtest, AI
  calls, storage, UI. The UI contains no calculation logic.
- No duplicated logic: a shared calculation lives in one function used
  everywhere.
- All settings, weights and thresholds live in one config file. No magic
  numbers in code.
- External services (price data, news and fundamentals, AI model) each sit
  behind one small interface so they can be replaced.
- API keys only in `.env`. Never hard-code a key.
- UI: React + TypeScript in `web/` talking to a thin local FastAPI layer. This
  replaces the brief's Streamlit and Plotly (decided by the user on 2026-12-23).
  The API and the screens contain no calculation logic; they serve and show
  what the Python modules compute. Colours of ratings come from the API too.
- The app is designed for windows at least 1600 px wide. Narrower windows must
  stay usable down to about 1280 px but are not optimised.
- The JSON shapes are defined once, in `stock_scanner/api/schemas.py`. The web
  app's types are generated from them: after a change run `pnpm gen:api` in
  `web/` and commit `web/openapi.json` and `web/src/api/schema.d.ts`. Never
  declare an API type by hand or edit the generated files. A test fails when
  they are out of date.
- Names and descriptions of signals, ratings, reasons and figures live in the
  Python definitions and reach the screens through `/api/meta`.
- `web/`: ESLint, Prettier and the type check without warnings; Vitest tests
  replace the network with `src/test/fakeApi.tsx`.
- No AI model in the scan, enrich or backtest steps. Signals and statistics are
  computed in code so they are exact and repeatable. The explanation step near the end of a
  run, the check on demand and the lessons of the monthly review are the only ones with a model.
- Nothing learned is applied by itself. A changed weight or a lesson takes effect only with the
  user's recorded approval, and nothing from fewer than 20 cases can be approved. The rules and
  settings under `[learning]` were fixed before the first review: do not tune them on the results.
- Tests do not call the network. External services are faked behind their
  interfaces.

## Data that must never be committed

Everything the app writes at run time goes under `data/`, which is ignored:
the database, the price cache, the history log, portfolio data, the AI
paper-trading ledgers, the lessons file and logs. Reference data that ships
with the app (for example universe member lists) lives outside `data/` and is
committed.

## Git rules

- `main` is protected by convention: no direct feature work on it and no
  force-push. History on `main` is never rewritten.
- One branch and one pull request per feature. Branch names:
  `stage-NN-short-name` for stage work, `fix/...` or `chore/...` otherwise.
- Commits are small and named for what they do. The pull request description
  says what was built, how it was verified, and any decision taken.
- A pull request is merged only when ruff is clean and all tests pass. Do not
  push code whose tests fail.
- Before every push, check the staged files against `.gitignore`: no `.env`, no
  database, no cached market data, nothing from the portfolio or AI-trading
  ledgers.
- At the end of every completed stage: update `PROGRESS.md`, commit with a
  message naming the stage, push, and merge the stage's pull request.

## Commands

Run everything from the repository root. `uv` manages Python and the packages.

```
uv sync                         # install (creates .venv)
uv run pytest                   # tests, no network needed
uv run ruff format .            # format
uv run ruff check .             # lint

uv run python -m stock_scanner.cli prices update      # download missing sessions, also of the stocks you hold
    --preset NAME               # another preset than the configured one
    --limit N                   # only the first N stocks of the preset
    --tickers "AAPL,BRK.B,^VIX" # exactly these, without the reference tickers
uv run python -m stock_scanner.cli prices status      # what is cached, stale, thin, failing
    --tickers "AAPL,SPY"        # list these tickers one by one
uv run python -m stock_scanner.cli universe refresh   # update the index member lists
    --index NAME                # only this index
uv run python -m stock_scanner.cli signals show       # current signals, warning signs and values
    --tickers "AAPL,JPM"        # required; computes the whole preset, about 30 seconds
uv run python -m stock_scanner.cli scan run           # the daily pipeline: prices, ratings, earnings and news, backtest, company figures, explanations, history log, a review of the results when one is due, alerts for held stocks, company profiles; rates, explains and logs the stocks you hold in any case
    --preset NAME               # another preset than the configured one
    --no-update                 # use the cached prices as they are
    --no-company                # download no company figures, profiles, earnings dates or news
    --no-explain                # write no explanations
uv run python -m stock_scanner.cli scan show          # the latest stored scan as a table; warning signs behind a line after the signals; held stocks are marked, those without a rank come last
    --top N                     # number of stocks
    --sort best                 # by the best strategy (the default), or short_term, medium_term, long_term
    --date YYYY-MM-DD           # the newest scan of that date
uv run python -m stock_scanner.cli backtest run       # backtest the cached prices and store it, no scan
    --preset NAME               # another preset than the configured one
uv run python -m stock_scanner.cli backtest show      # the latest stored backtest as a table
    --kind signals              # with the warning signs in a part of their own, or groups (combinations) or ratings (bands of the strategies, with both validation numbers)
    --horizon 20                # sessions after the day of the signal: 5, 20 or 60, for ratings also 252; without it ratings are shown at the horizons of each strategy
    --regime all                # or market_high, market_low: days by market conditions
    --date YYYY-MM-DD           # the newest backtest as of that date

uv run python -m stock_scanner.cli chance fit         # fit and check the model of the chance of gain on the cached prices and store it, about a minute
    --preset NAME               # another preset than the configured one
uv run python -m stock_scanner.cli chance show        # evidence, no rating: how good it was on later years and at each fit, the logged chances against what happened, breakouts from a long low base
    --horizon 20                # only this horizon: 5, 20, 60 or 252 sessions
    --tickers "AAPL,JPM"        # the chances of these stocks in the latest scan instead
uv run python -m stock_scanner.cli chance status      # the model in use, its age, when it is fitted again

uv run python -m stock_scanner.cli plan show          # how to act by the rules of each strategy, as of the latest scan
    --tickers "AAPL,JPM"        # required; also a stock without a rating
uv run python -m stock_scanner.cli plan test          # how the plans did on past prices, per year too
    --strategy NAME             # only short_term, medium_term or long_term

uv run python -m stock_scanner.cli company update     # download missing and old company figures and profiles, also of the stocks you hold
    --preset NAME               # another preset than the configured one
    --limit N                   # only the first N stocks of the preset
    --tickers "AAPL,BRK.B"      # exactly these
uv run python -m stock_scanner.cli company status     # how complete and how old they are
    --preset NAME               # another preset than the configured one
uv run python -m stock_scanner.cli company show       # what the company does, quality rating, next earnings, news
    --tickers "AAPL,JPM"        # required; uses only what is stored
uv run python -m stock_scanner.cli company enrich     # earnings dates and news of the top stocks and those you hold
    --tickers "AAPL,JPM"        # instead of the top stocks of the latest scan

uv run python -m stock_scanner.cli explain run        # write the missing explanations of the latest scan; needs no prices
    --tickers "AAPL,JPM"        # instead of the top stocks
uv run python -m stock_scanner.cli explain show       # stored explanations of the latest scan
    --tickers "AAPL,JPM"        # required
uv run python -m stock_scanner.cli explain status     # provider, model, prices, cost of explanations, checks and lessons today and per day

uv run python -m stock_scanner.cli check run          # check any stock: prices, news, price reaction, assessment; needs a stored scan
    --tickers "AAPL,JPM"        # required; a check younger than [check] cache_hours is shown again
    --refresh                   # download again; the text is written again only if something changed
uv run python -m stock_scanner.cli check show         # the newest stored check, no download
    --tickers "AAPL"            # required

uv run python -m stock_scanner.cli history log        # log the latest stored scan and fill in due outcomes, no scan
uv run python -m stock_scanner.cli history show       # what was logged about a stock and what happened afterwards
    --tickers "AAPL,JPM"        # required
uv run python -m stock_scanner.cli history status     # how much is logged, which outcomes are awaited
uv run python -m stock_scanner.cli track show         # how good the outlooks were, against the base rate

uv run python -m stock_scanner.cli learn review       # review the results now, from the cached prices, about a minute; applies nothing
    --preset NAME               # another preset than the configured one
uv run python -m stock_scanner.cli learn show         # the newest review: figures per part of a strategy, the proposal or why there is none, lessons
uv run python -m stock_scanner.cli learn status       # versions in effect, next review, what waits for you, what the AI model is told about its record
uv run python -m stock_scanner.cli learn approve      # put a proposal into effect, or decide against it with `learn reject`
    --id N                      # required
uv run python -m stock_scanner.cli learn undo         # take back an approved change of a weight
    --id N                      # required: the version of the weights that it made
uv run python -m stock_scanner.cli learn lessons      # the lessons that the AI model is given
    --remove N                  # remove this one

uv run python -m stock_scanner.cli portfolio show     # recorded positions and totals; nothing is ever ordered
uv run python -m stock_scanner.cli portfolio position # the positions of one stock: transactions, snapshots, plans
    --ticker AAPL               # required
uv run python -m stock_scanner.cli portfolio buy      # record a purchase, or a sale with `portfolio sell`
    --ticker AAPL --price 210.50   # required
    --shares 10                 # or --amount 2000, the money for the shares without fees
    --date YYYY-MM-DD           # today if omitted
    --fees 1 --note "text"      # optional
    --strategy short_term       # purchase only: follow this plan (or medium_term, long_term)
uv run python -m stock_scanner.cli portfolio split    # decide whether a split changed the number of shares
    --ticker HON --date 2026-06-29   # required
    --apply                     # or --ignore
uv run python -m stock_scanner.cli portfolio export   # write transactions.csv and positions.csv
    --out DIR                   # required; a folder outside the repository or under data/

uv run python -m stock_scanner.cli alerts show        # current alerts for the held stocks, with suggested actions
    --all                       # also those marked as seen
uv run python -m stock_scanner.cli alerts check       # check all positions against the newest scan now; `scan run` does it too
uv run python -m stock_scanner.cli alerts log         # all alerts, also those over, and what the price did afterwards
    --tickers "AAPL,JPM"        # only these stocks
uv run python -m stock_scanner.cli alerts rules       # what raises an alert, with the numbers of the settings
uv run python -m stock_scanner.cli alerts seen        # mark as seen, so that it no longer counts
    --id N                      # or --all, every current one

uv run python -m stock_scanner.cli app                # start the app and open the browser
    --port N                    # another port than the configured one (8321)
    --no-browser                # only start the server
uv run python -m stock_scanner.cli api schema --out PATH   # write the OpenAPI document
```

The company figures, earnings dates and news of `company update`, `company enrich` and `scan run`
need `FINNHUB_API_KEY` in `.env`; without it `scan run` completes with a notice. The company
profiles come from Yahoo and need no key; their first download takes about 40 minutes. The first
download of all figures takes about an hour; it can be interrupted and started again.

Explanations are samples written by code unless `[explain] provider` is `"anthropic"`, which
needs `ANTHROPIC_API_KEY` in `.env` and costs money. There is deliberately no CLI option for
it. Until the user says otherwise, nobody switches it on or runs the real client (see
`PROGRESS.md`).

The web app, from the folder `web/` (Node 24, pnpm):

```
pnpm install
pnpm build        # into web/dist, which the `app` command serves; restart the app after
pnpm dev          # dev server with reload; needs `app --no-browser` running for /api
pnpm test         # Vitest
pnpm lint         # ESLint and Prettier check
pnpm format       # Prettier
pnpm typecheck    # TypeScript, and whether the generated API types are current
pnpm gen:api      # write openapi.json and generate the API types from it
```

## Module map

- `config/defaults.toml`: every setting. `config/settings.local.toml` (not
  committed) overrides single values.
- `stock_scanner/config.py`: loads and validates the settings.
- `stock_scanner/api_keys.py`: the only reader of `.env`. A key never appears in a
  log, an address or an error message.
- `stock_scanner/market_calendar.py`: trading sessions; the only user of
  `exchange_calendars`.
- `stock_scanner/locks.py`: file locks. A check on demand is refused while the pipeline runs,
  except in its last phase, the download of company profiles, and there is one check at a time.
- `stock_scanner/universe.py`: presets, member lists, canonical ticker form
  (`BRK.B`). The lists are in `stock_scanner/resources/universes/`.
- `stock_scanner/universe_refresh.py`: downloads and checks the member lists.
- `stock_scanner/prices/provider.py`: the price source interface.
- `stock_scanner/prices/yfinance_provider.py`: Yahoo adapter for prices, and the settings
  of `yfinance`. The only other user of `yfinance` is `company/yahoo_profile.py`.
  Every call holds `YFINANCE_LOCK`, because its state belongs to the whole process.
- `stock_scanner/prices/store.py`: the price cache, `data/prices.sqlite`. A
  change to its tables is a new step at the end of the migration list.
- `stock_scanner/prices/updater.py`: decides what to download, retries, detects
  splits, dividends and missing sessions, refuses a full history much shorter
  than the cached one, aborts when the provider is down.
- `stock_scanner/prices/coverage.py`: what the cache holds, and which tickers
  look stale or thin.
- `stock_scanner/prices/adjust.py`: the split and dividend adjustment.
  Everything after the cache works on its output. Signals use the adjusted
  columns; `raw_close` (the price really traded that day, later splits undone)
  is only for the price filter and display. Give it the history up to the newest
  cached bar, not a part cut off at an earlier date.
- `stock_scanner/indicators.py`: moving averages, RSI, MACD, on-balance volume,
  swing points, the lowest low since a swing low, weekly averages. Pure functions;
  periods are arguments.
- `stock_scanner/eligibility.py`: the universe filters per day, and which of
  them a ticker fails.
- `stock_scanner/signals/definitions.py`: the registry of signals: id, group,
  name, description. `WARNINGS` is the registry of the warning signs, apart from it: they are
  only shown. Nothing that rates, groups, learns or explains may use them
  (`tests/test_warnings_display_only.py`). `SIGN_KINDS` names the two kinds.
- `stock_scanner/signals/rules.py`: one function per signal and per warning sign. A warning sign
  is the rule of a good sign on mirrored prices, with the same settings.
- `stock_scanner/signals/engine.py`: all signals of one ticker or of the whole
  universe, for every day of the history, and the names of the values behind
  them (`details`). The warning signs are in `warnings`, never in `active`. No look-ahead: a value on a day uses
  only bars up to that day; `tests/test_universe_signals.py` checks it.
- `stock_scanner/strategies.py`: the registry of the strategies (short-, medium-, long-term), of
  their components and of the orders of the list: names and descriptions. The weights, signals and
  horizons are in `[strategies]` of the settings. Also the names of the ratings retired on
  2026-12-25 ("All groups", "Best entry"), which old records still hold.
- `stock_scanner/rating.py`: group scores, the component scores and the signs part of the strategy
  ratings, a rating with company quality and the points of each part, the best strategy, the
  colour. A rating is a checklist of good signs, not a chance. Its definitions were fixed before
  their first backtest; do not tune them to its result.
- `stock_scanner/company/provider.py`: the interface of the company data source, its
  data types and its kinds of errors.
- `stock_scanner/company/finnhub_provider.py`: the only code that talks to Finnhub.
  Its calendar is cut off at 1,500 entries, the earliest dates first, and lists a
  company under one share class; both are handled here. A news answer holds about 250 items at
  most, the newest ones: the older days are asked for again, and what is still missing is
  reported as a `NewsGap`. `rate_limit.py` spreads the calls.
- `stock_scanner/company/figures.py`: the registry of company figures and how each is
  computed from the provider's fundamentals.
- `stock_scanner/company/refresh.py`: the rules of a refresh, `refresh_stale`, which figures and
  profiles share. Decides which figures are old, downloads and
  stores them; when a run gives up.
- `stock_scanner/company/enrich.py`: the top stocks of every strategy without duplicates,
  and their earnings dates and news. `stocks_to_enrich` and `stocks_to_explain` put the held stocks
  before them; every place that chooses stocks for a run uses these.
- `stock_scanner/company/identity.py`: name and sector of any stock, also outside the list, and the
  sector its quality is ranked in.
- `stock_scanner/company/profile_provider.py`: the interface of the source of company profiles
  (description, sector, industry, country, employees, market value, website).
- `stock_scanner/company/yahoo_profile.py`: Yahoo adapter for profiles.
- `stock_scanner/company/profiles.py`: which profiles are due, by the rules of `refresh_stale` in
  `refresh.py`, and how complete they are. Ratings never use a profile.
- `stock_scanner/company/summary.py`: the first sentences of a description, the size classes and
  the facts about a company. Code, no AI model. The sector is that of the member lists, which
  the ratings use; only a stock in no list has that of the profile.
- `stock_scanner/company/overview.py`: quality ratings and coverage of a preset from
  what is stored; the quality of a scan on its two dates (`scan_quality`), and that of stocks
  outside the preset, each ranked on its own so that it changes no other.
- `stock_scanner/company/earnings.py`: the next report of each stock in sessions, and
  the flag `EARN`.
- `stock_scanner/company/texts.py`: the notices about missing figures and profiles and failed
  downloads.
- `stock_scanner/texts.py`: what the screens say about ratings, quality, the flag
  and news, and about a scan or backtest from before the strategies.
- `stock_scanner/quality.py`: figures as ranks among companies, and the quality
  rating; no rating with fewer figures than `min_figures`.
- `stock_scanner/market_conditions.py`: the market conditions number, and the
  names of its components and figures.
- `stock_scanner/invalidation.py`: the invalidation level, the nearest support below the close.
  It uses the lowest low since the swing low, not the swing low, which can be broken already.
- `stock_scanner/explain/`: the written explanations. They, the check on demand and the
  lessons of a review (`learning/run.py`) are the only steps with an AI model, and all call it through this package. `provider.py` the model interface and its errors, `schema.py` the answer of a model,
  `explanation.py` the checked explanation as stored, `base_rate.py`, `ask.py` asks a model
  and again after an unusable answer, `inputs.py` the input
  document and its fingerprint, `guidance.py` its parts about the approved lessons and the model's
  own record, `prompt.py` the instructions (raise `PROMPT_VERSION` with every
  change; a test pins the text), `checks.py` refuses answers that break a rule, `sample.py` the
  stand-in without AI, `anthropic_model.py` the only user of the `anthropic` SDK,
  `selection.py` the model that the settings choose, `cost.py`, `run.py` writes, reuses and
  stops at the cost limit, `report.py`, `texts.py`.
- `stock_scanner/analysis.py`: loads a preset once and computes signals, group
  scores, the signs part of the strategy ratings and market conditions for every date; finds the scan
  date. The scan and the backtest both read its result and recompute nothing. `analyse_stock` is the
  same for a single stock, with the preset (`Peers`) as a reference that it does not alter.
- `stock_scanner/scan.py`: `run_scan` takes the signs of an analysed preset on the scan
  date, `rate_scan` combines them with company quality and can be repeated without prices; the
  exclusion reasons; the best strategy, the order and the ranks in each of the four orders. `sort_rows` is
  the only rule for the order of stocks, also between equal ratings. Downloads and
  stores nothing.
- `stock_scanner/unranked.py`: rates the held stocks that a scan does not rank: outside the list, or
  failing the filters. They are in `ScanResult.unranked`, never in `rows`, so no rank, count,
  statistic or model sees them; use `rated` only where both are meant. Nothing about the other
  stocks may depend on what the user holds (`tests/test_held_in_run.py`).
- `stock_scanner/backtest/`: what happened after past signals. `outcomes.py`
  forward returns and largest drops, `subjects.py` what is reported on and which
  stock-days belong to it (also those of one stock today), `regimes.py` which
  market regime a day belongs to, `cases.py` the cases of an analysis and the
  statistics of chosen ones,
  `validation.py` whether higher rating bands did better, `stats.py` the figures of a set of cases, `result.py` the result
  with the comparison with the baseline and the correlation of the rating bands,
  `run.py` puts it together (each strategy is checked at its own `check_horizons`; one that is not
  in `[backtest] horizons` has figures for the bands of these strategies only),
  `texts.py` names, sentences (also what followed a sign, `sign_past_text`, and in one line for the alerts, `sign_past_line`) and the notes that every
  display must show. Figures whose `enough_cases` is false are stored, but a display must
  not show them.
- `stock_scanner/chance/`: the "chance of gain", a probability by a model that code fits to past
  prices; no AI model. It is kept as evidence and is no rating: no list shows it or is sorted by it
  (decided by the user, because its check on later years failed). `features.py` the registry of its features and their values (raise
  `FEATURES_VERSION` with every change to how one is computed), `cases.py` the past stock-days with
  their outcomes, `model.py` the scorecard (`fit_scorecard` is the only function that knows the
  method), `check.py` the walk forward by year and the rule for "confirmed", which
  also asks for the right order among the stocks of one day, `fit.py` the model as
  stored, when it is usable and when it is due, `score.py` the chances, time span and
  contributions of single stocks, `horizons.py` the time spans, `base_breakout.py` a count of what
  followed breakouts from a long low base (not part of the model), `texts.py` names and the notes
  that every display must show. The settings under `[chance]` were fixed before any result was
  seen: never tune them on the test years. A horizon that is not confirmed is always marked.
- `stock_scanner/plans/`: "how to act", one plan per strategy (`Strategy`): fixed rules for a buy
  limit, a stop-loss, a sell level and a time limit, for the long term a moving exit level, and the
  test of the same rules on past prices. No AI model. `rules.py` every level, for many days at once:
  the shown plan and the simulation both take theirs from it, `plan.py` the plan of one stock on one
  day in dollars as traded that day, `rule_texts.py` the rule of each level as a sentence with its
  numbers, `simulation.py` the trades after an entry signal (one at a time per stock; what a daily
  bar leaves open goes against the trade), `figures.py` their figures, `backtest.py` the test
  overall and per entry year, compared with just holding and with the same rules in any stock,
  `texts.py` names and the notes that every display must show. Figures whose `enough_trades` is
  false are shown, but marked. The settings under `[plans]` were fixed before the rules were first
  run on real prices: never tune them on the results.
- `stock_scanner/plans/run.py`: tests the plans of all strategies on an analysis. The entry signal:
  the signs part of the strategy's rating is at least `[strategies] min_rating`; past company
  quality is not known. It was fixed before the first real run and is not tuned on the results.
- `stock_scanner/plans/on_demand.py`: the plans of one stock from the cached prices up to the date
  of the newest scan, never a later bar, and the newest stored test.
- `stock_scanner/storage/plan_store.py`: the tests of the plans, stored with a backtest run. In the
  same file and with the same migration list, append-only. An older backtest has none.
- `stock_scanner/charts.py`: bars, averages and levels of a price chart.
- `stock_scanner/pipeline.py`: the daily pipeline and the names of its phases, used by
  `scan run` and by the background job. Outcomes are filled in before the explanations,
  which are given them; the history log follows, then the alerts for held stocks, and the company
  profiles, which nothing else waits for, are last. Between the log and the alerts comes the review
  of the results if one is due. `review_results` makes one at any time. After the backtest the chance of gain is fitted again if it is due, which
  gives another scan; else the stored model is applied. `score_chances` compares the logged chances
  with what happened. The scan is stored before the long download of
  company figures; new figures give a second scan. Problems with company data become
  notices and never stop a run.
- `stock_scanner/jobs.py`: runs the pipeline in a worker thread, one at a time,
  with its status.
- `stock_scanner/storage/sqlite.py`: opens and migrates a database file.
  Connections belong to one thread: open them where they are used. One thread at a time migrates.
- `stock_scanner/storage/app_store.py`: stored scans and backtests,
  `data/app.sqlite`. A change to its tables is a new step at the end of the
  migration list. Scans and backtests from before the strategies stay in the file unchanged, but
  are never loaded: `no_scan_text` and `no_backtest_text` say so.
- `stock_scanner/storage/company_store.py`: company snapshots, failed downloads,
  earnings dates and news, in the same file and with the same migration list.
  Append-only: the provider has no history of its figures, so this is the record.
- `stock_scanner/check/`: the check of one stock on demand. `reaction.py` how the price reacted
  to the news of a session, as pure functions, `schema.py` the answer of a model (that of an
  explanation and three more parts), `inputs.py` the choice of news and the input document (that
  of an explanation and the reactions; never the latest price or the time), `prompt.py` the
  instructions (made of sections of `explain/prompt.py`: a change there needs a new
  `PROMPT_VERSION` and a new `CHECK_PROMPT_VERSION`), `answers.py` refuses answers that break a
  rule, `sample.py` the stand-in without AI, `result.py` a check as stored, `run.py` the steps
  and when a stored check is used again, `texts.py`. The rating comes from the functions of the
  scan (`analyse_stock`, `rate_stocks`), what needs the whole market from the newest stored
  scan and backtest.
- `stock_scanner/storage/chance_store.py`: every fitted model with its check, in the same file and
  with the same migration list. Append-only, the database refuses changes.
- `stock_scanner/storage/check_store.py`: checks and failed tries with their cost, in the same
  file and with the same migration list. Append-only, the database refuses changes.
- `stock_scanner/storage/model_costs.py`: cost per day of explanations, checks and requests for lessons. Each has
  its own limit.
- `stock_scanner/storage/profile_store.py`: company profiles, in the same file and with the same
  migration list. Append-only; the newest download counts.
- `stock_scanner/storage/download_log.py`: when something was downloaded per ticker and what
  failed, shared by `company_store.py` and `profile_store.py`.
- `stock_scanner/assessment.py`: which written text about a stock is shown beside a scan, the
  daily explanation or a later check on demand, for the details and for the list.
- `stock_scanner/storage/explanation_store.py`: explanations and failed tries with their cost, in
  the same file and with the same migration list. Append-only.
- `stock_scanner/history/`: the history log. `entry.py` the snapshot of one assessed
  stock, `record.py` who gets an entry on a run (top stocks, tracked ones for
  `track_sessions` sessions, and held ones; `held_only` if that is the only reason, and then its
  chance of gain is not scored) and what is in it, `outcomes.py` the rules of the return
  after a scan date, `fill.py` stores those that the cached prices decide, `recall.py`
  the earlier entries that an explanation is given (never of the same scan date, no
  outcome decided later), `timeline.py` what was logged about one stock and what followed
  (shared by `history show` and the web API), `status.py`, `texts.py`.
- `stock_scanner/storage/history_store.py`: log entries and outcomes, in `data/app.sqlite`.
  In an entry of a check on demand (`source`), `explanation_id` is the id of the check.
  An entry from before the strategies is read with its retired ratings.
  The database itself refuses every change and deletion (triggers). What becomes known
  later goes into the outcomes, never into the log.
- `stock_scanner/track_record/`: how good the outlooks were, as pure functions on
  entries and outcomes. `cases.py` which outlooks count (samples never do for a model;
  the first of a day by a model counts), `figures.py` hit rate, calibration, Brier
  score, news adjustment per rating (retired ones too), `outlooks.py` how each logged outlook ended and why it does not
  count, `record.py` puts it together, `texts.py` names and the notes
  that every display must show. Unlike in the backtest, figures with `enough_cases`
  false are shown, with their number and marked.
  `chances.py` compares the logged chances of gain with what happened, beside the normal chance.
  An outlook of an AI model that was logged late (`late_after_sessions`) never counts; the
  base rate alone is not subject to this.
- `stock_scanner/portfolio/`: what the user bought and sold. It only records. Private: no number of
  shares and no amount of money may reach the AI step, a log line, a refusal, a URL or a test. Exact
  numbers (`Decimal`, splits as `Fraction`) from the form to the totals, rounded only when shown.
  `money.py` rounding, and cached prices without their 32-bit noise, `transactions.py` a transaction
  and what cannot be right, `splits.py` shares and prices in today's shares, computed when read (a
  transaction of the split day is already in new shares). Yahoo reports spin-offs as splits: a ratio
  that is not plain (`max_plain_smaller`, `max_plain_larger`) is not applied until the user decides,
  and the user can switch off a plain one. Prices compared with a price paid come from
  `bars_in_own_shares`, never from the raw cache. `positions.py` positions at average cost,
  `benchmark.py` the same money in the index, `summary.py` the figures of a position and the totals,
  `snapshot.py` what the app showed at a purchase (never computed again; a change of its form needs
  a new `SNAPSHOT_VERSION`), `plan_status.py` what became of the plan and the invalidation level
  since, by the functions of `plans/`, `record.py` records, changes and deletes, stores decisions
  about splits, and refuses what would sell more than was held on any date, `view.py` reads
  everything for the screens, `export.py` the CSV files, `texts.py`. `held.py` is all that the run,
  the AI step and the scan screens get: which stocks are held and since when.
- `stock_scanner/alerts/`: alerts for the held stocks. Fixed rules, no AI model, and nothing about an
  alert may reach one. The settings under `[alerts]` were fixed before the rules were first run on
  real prices, but for one correction after it (`large_fall_always`): never tune them on the results.
  All is as of the newest scan, never a later bar. Only the event that ended a plan raises an alert.
  `definitions.py` the registry of the triggers (level, condition or event, suggested action) and of
  the facts, `alert.py` the data types, `position.py` what the rules know about a position,
  `rules.py` one function per trigger, which finds something, nothing, or says why it cannot be
  checked (that never ends an alert), `log.py` what is new, over or too soon to repeat, as pure
  functions, `evaluate.py` checks the positions and stores the result (`check_alerts`; after a
  changed record `check_after_change`, called by the API and the commands), `after.py` what the
  price did after the alerts, `notify.py` the desktop notification of a run (stocks only, never a
  price; tests must not show a real one), `view.py` reads everything for the screens, `texts.py` the
  sentences, built from the stored facts when they are read. No price in a log line. The level of an
  alert is that of the registry now; the one in the log is only a record of the day. `view.py` says
  once why a rule could not be checked for any stock (`not_checked_for_all`).
- `stock_scanner/storage/alert_store.py`: the log of alerts and their ends (append-only, the
  database refuses changes), the marks "seen" and the last check per stock. In
  `data/portfolio.sqlite` with the migration list of `portfolio_store.py`, never in `app.sqlite`.
- `stock_scanner/storage/portfolio_store.py`: transactions, the snapshots of purchases and the
  decisions about splits, in a file of its own, `data/portfolio.sqlite`, with its own migration
  list. Unlike the logs it can be changed: the user corrects typing errors. Numbers are stored as
  text, never as binary numbers.
- `stock_scanner/learning/`: learning from results. `parts.py` what followed where a part of a
  strategy was on and where it was off, on logged stocks and in the backtest (by its cases),
  `weights.py` when a changed weight is proposed (the live difference must also be clear: it
  and its standard error are measured over the scan dates, because the stocks of one date share the
  move of the market) and the versions of the weights, `summary.py` the
  scored outlooks of AI models by category, `lessons.py` a lesson, its checks (its number of cases
  comes from the summary, never from the model), its versions and its flag, `lesson_schema.py`,
  `lesson_prompt.py` (raise `LESSON_PROMPT_VERSION` with every change), `lesson_sample.py` the
  stand-in without AI, `calibration.py` the record of one model, `proposals.py` the one rule for
  what can be approved, `review.py` a review as pure functions (one change per strategy at most,
  because weights count relative to each other, and none for `review_days` after a change of that
  strategy, `pausing_change`, which `decide.py` enforces too) and when one is due (a review without a live case does
  not put off the next), `run.py` makes
  and stores one and asks for lessons, `decide.py` the only code that puts something into effect,
  `in_effect.py`, `view.py` reads everything for the screens, `texts.py` names, the questions asked
  before a decision and the notes that every display must show. Stocks logged only because the user holds them are never in it.
- `settings_in_effect` in `learning/in_effect.py` is the only way to the approved weights: whatever
  rates something calls it once at its start and passes the result on. The settings from the files
  stay the untouched defaults. `strategies.weights_version` travels with them into every stored
  scan, backtest, check and log entry (`tests/test_learning_in_effect.py`).
- `stock_scanner/storage/learning_store.py`: reviews, proposals, decisions, versions of weights and
  lessons, requests for lessons, in `data/app.sqlite` with the same migration list. Append-only; the
  database also refuses to approve what is not actionable. `data/lessons.md` is a copy of the
  lessons to read; editing it changes nothing.
- `stock_scanner/about.py`: application name, version and the disclaimer.
- `stock_scanner/api/`: the web API. `schemas.py` the JSON shapes, `convert.py`
  results to shapes (a sample explanation loses its marker in each text there and gets one
  notice instead), `convert_history.py` the same for the track record and the history log,
  `convert_check.py` for a check on demand, `convert_portfolio.py` for the portfolio, `convert_alerts.py` for the alerts, `convert_plans.py` for the plans
  and their tests, `convert_chance.py` for the chance of gain, `convert_learning.py` for the reviews and what was learned (a sample lesson loses its marker too),
  `convert_figures.py` the figures on forecasts that it shares with the track record, `routes.py` the endpoints (only the POST of a check
  starts one; the GET never does), `app.py` puts the app together
  and serves `web/dist`, `server.py` runs it.
- `stock_scanner/logging_setup.py`: console and rotating log file.
- `stock_scanner/cli.py`: argument parsing and printing only.

In `web/src/`:

- `api/`: `schema.d.ts` (generated), `types.ts` (short names for it),
  `client.ts` (the only code that calls the API), `queries.ts` (hooks).
- `app/`: routes, navigation, header, footer. `sections.ts` is the one list of the sections: path,
  name, icon and a description of what the section is for. `AppSidebar.tsx` shows them at the left
  edge, one under another, with the title of the app above them, and a button that collapses it to a
  strip of icons. Expanded, the description is the tooltip of an info icon beside each link, never
  inside it; collapsed, it stands under the name in the tooltip of the link.
  `useSidebar.ts` decides whether it is collapsed: by the user's choice, kept in the browser's
  `localStorage`, and without one it is expanded from a window width of 1600 px on. The header has
  neither title nor navigation and stays on one row in windows from 1280 px on. Its parts give way
  by the width of the header itself (container queries), so the state of the sidebar needs no rule;
  all widths are in `headerRoom.ts`: the market sentence first (below 1000 px, during a run below
  1410 px), then the scan time (750 px, during a run 1200 px), then during a run the date of the
  prices (1010 px) and the progress bar (850 px), last the name of the phase, which is cut off. The
  market sentence is cut off before it is left out.
  `AlertCount.tsx` is the number of alerts not marked as seen, `LearningCount.tsx` that of the
  proposals waiting for a decision, both as the server counts them.
  `AppShell.tsx` holds the forms of the portfolio, `RecordProvider.tsx`, for every page.
  `CheckBox.tsx` is the header's box for any ticker.
- `features/scanner/`: the Scanner page. `view.ts` is its state (filters, order,
  selection, chosen plan, expanded rows) and the form of it in the URL, `filterStocks.ts` applies the filters and knows the
  rank and the position of a stock in each order. `StockBrowser.tsx` puts the page
  together: `Toolbar.tsx`, `ExclusionCounts.tsx`, `StockTable.tsx` (the virtualised table under
  `RatedTable.tsx` and `ExcludedTable.tsx`, whose rows end with `MoreButton.tsx`, which opens the
  details), `DetailsPanel.tsx` (the frame),
  `DetailsLayout.tsx` (the header and the scrolling part) and its content, `StockDetails.tsx` for a
  rated stock and `ExcludedDetails.tsx` for one without a rating. Three short sections come first:
  `CompanySection.tsx`, then why it is rated so and the outlook, both in `AssessmentSections.tsx`.
  Below them are `SimilarCases.tsx` for the backtest of the
  stock's groups, rating bands and signals, `StrategyRatings.tsx` (the best
  strategy and the three ratings), `HowToAct.tsx` of `features/plans/`, `CompanyQuality.tsx`, `StockChanceSection.tsx` of
  `features/chance/`, `EarningsSection.tsx` and `NewsSection.tsx`.
  A row of a rated stock shows one rating, `StrategyCell.tsx`, and expands on a click, Enter or
  Space (`ExpandButton.tsx`) to `ExpandedRow.tsx`; a row of an excluded stock opens the details.
  `StrategyLines.tsx` shows the three strategies there and in the details, with `StrategyChip.tsx`,
  `RatingBar.tsx`, `RatingChange.tsx` and `StrategyChecklist.tsx`. `SignalTags.tsx` shows the badges of
  the signs in one line, the good ones first; a "+n" with a warning behind it is itself a warning.
  `RatingBreakdown.tsx` lists all signs in the details, by group and the warning signs apart, with
  `SignList.tsx`. The button "How to act" opens the details
  at the plan of the strategy, as a step that the back button takes back. A rating never stands without
  the mark of the backtest visible beside it. Each stock of the table is its own `tbody`, whose
  height is measured while it is expanded. `currentRow.ts` tells the parts of a row whether the
  keys act on it: only its controls are tab stops. `RowHint.tsx` is a hint in a table row.
  The newest written text of a stock is loaded once, in `StockDetails.tsx`.
  `AssessmentSections.tsx` shows it with its dates, or why there is none; opening the details never
  writes one, only its button "Write assessment" does, and the page stays. `isOfAnotherDay.ts` tells
  a text of a check that is newer than the scan. `ExplainedText.tsx` marks the other texts, which
  stand beside the data they are about. `NewsSourceLine.tsx` and `NewsLink.tsx` are the sources of a statement,
  `ExplanationTag.tsx` the mark in the table, `UnrankedTags.tsx` those of a held stock without a rank. `HistorySection.tsx` is what was logged about
  the stock. `CompanySection.tsx`, `ExplanationParts.tsx`, `InvalidationLevel.tsx` and
  `NewsItemLines.tsx` are shared with the page of a check, `ScannerLink.tsx`, the link to the row of a
  stock, with that page and the one of a position.
- `features/check/`: the page of a check on demand, `/check/:ticker`. `useStartCheck.ts` is what
  the check buttons outside the page do: the click sends the request, then the page opens, which
  only reads. So a reload or the back button never starts a check. `CheckPage.tsx` is the head
  and the states without a result, `CheckResult.tsx` puts the result together: `CheckData.tsx`
  (dates, latest price, notices), `WhatHappened.tsx`, `ReactionTable.tsx`, `CheckedRatings.tsx`.
  `CheckProgress.tsx` says what a running check does, here and in the details of a stock.
- `features/backtest/`: the Backtest page. `view.ts` is its state and the form of it
  in the URL, `statistics.ts` finds and orders the figures, `columns.ts` names and
  formats them. `BacktestTables.tsx` puts the page together: `StatisticsTable.tsx`
  with `DifferenceBar.tsx`, `RatingCheckSummary.tsx` and the notes (part of
  every display of the figures). `RatingCheckMark.tsx` says beside a rating whether
  the backtest confirms it at the first horizon of its strategy (`is_main`).
- `features/trackRecord/`: the Track record page. `view.ts` is its state (model, horizon) and
  the form of it in the URL. `TrackRecordSections.tsx` puts the page together:
  `SideBySideTable.tsx` (a model beside the base rate) under `Forecasts.tsx`, with
  `CalibrationBar.tsx`; `AdjustmentTables.tsx`, `LoggedOutlooksTable.tsx`.
- `features/learning/`: the Learning page, `/learning`. Sentences, questions, verdicts and marks come
  from the API (`texts` of the answer). `LearningSections.tsx`, loaded when the page is first opened,
  puts the page together and sends the decisions: `ReviewStatus.tsx` (what is in effect, "Review now"; a review that was started before a
  reload is known from `review_running`), `WaitingProposals.tsx`, the only place with "Approve" and
  "Reject", and only for what the API says waits (`is_waiting`), `NewestReview.tsx` with
  `OutlookSummary.tsx`, `OtherProposals.tsx` (too few cases, samples, decided ones; never a button),
  `WeightsInEffect.tsx`, `LessonsInUse.tsx`, `OwnRecord.tsx`. `EvidenceTable.tsx` shows the live and
  the backtest figures of parts and of proposals (`proposalRows.tsx`). `ConfirmDialog.tsx` asks once
  before an approval, before a change is taken back and before a lesson is removed; a rejection does
  not ask. `DecisionNotice.tsx` says at the lower edge what a decision did or why it was refused.
  The page shares `AdjustmentTables.tsx` and `SideBySideTable.tsx` with the track record. A decision
  changes no stored rating; the meta data, whose shares follow the weights in effect, load again.
- `features/portfolio/`: what the user bought and sold, as recorded here. Every amount, average and
  percentage comes from the API, and none ever goes into the URL, the page title or a message
  that stays. `PortfolioPage.tsx` (`/portfolio`) has `Totals.tsx`, `PortfolioNotices.tsx`,
  `BrokenHistories.tsx` (records that do not add up, which have no page of their own) and two
  `PositionTable.tsx`. `positionColumns.ts` names the figures of a position once, for the tables
  and for the head of its page; `PositionCells.tsx` shows them, those of the newest purchase where
  there are several. `PositionPage.tsx` (`/portfolio/:id`) has `TransactionTable.tsx`,
  `SplitList.tsx`, `IndexSection.tsx` and a `PurchaseSection.tsx` per purchase with
  `PurchaseComparison.tsx`, then beside now. The id of a position is that of its first purchase and
  can change: `findPosition.ts` finds it again. `HeldTag.tsx` is the mark of a held stock, with a
  triangle to its alerts while a serious one is not seen; it asks for the portfolio itself, because
  the rows of the table are memoised.
  `record/`: `recordContext.ts` opens the dialogs from anywhere, `BuyButton.tsx`,
  `RowBuyButton.tsx` and `SellButton.tsx` do so. `TransactionDialog.tsx` is the form for a purchase, a sale
  and a correction, with `TransactionForm.tsx`; `DeleteDialog.tsx` asks before a deletion;
  `RecordedNotice.tsx` says above the footer what was stored. `readNumber.ts` reads a typed comma
  as a decimal point and refuses separators for thousands; whether a value is allowed is decided
  by the API. No wording may read like an order to a broker.
- `features/alerts/`: the alerts for held stocks, `/alerts`. Sentences, suggested actions, rules and
  counts come from the API, the names of the levels from `/api/meta`. `view.ts` is the state of the
  page (list, level, seen ones, stock) and the form of it in the URL. `CurrentAlerts.tsx` puts the
  current list together: the alert about the market, a `StockBlock.tsx` per stock (`stocks.ts`
  groups, sorts and filters), `AlertRules.tsx`, the folded rule table. `useUnseenAtFirst.ts` keeps an
  alert in its place, and in the filtered list, when it is marked. `AlertLogSections.tsx` is the
  log: `AfterFigures.tsx`, what the price did by trigger, and `AlertLogTable.tsx`. `AlertItem.tsx` is
  one alert with its mark, also in `PositionAlerts.tsx`, the section on the page of a position.
  `AlertMark.tsx` is the mark in the table of positions. `LevelTag.tsx` shows a level always as a word
  with an icon; only "serious" has a colour, and a seen one has none. `UnseenDot.tsx` marks what is
  not seen. A mark shows at once (`useMarkAlerts` in `queries.ts`) and is taken back if it fails.
- `features/plans/`: the plans and their test on past prices. `HowToAct.tsx` is the section in the
  details of a stock: `PlanLevels.tsx` the prices with their rules, and always with them
  `PlanTestSummary.tsx`, what the same rules did against just holding. `StockDetails.tsx` loads the
  plans and gives the chosen levels to the chart. `PlanTests.tsx` is the kind "Plans" of the Backtest
  page, the whole test. `returnColumns.ts` names and formats the figures of both, `exitShares.ts`
  says how trades ended. Neutral colours: no level looks like a warning or a promise.
- `features/chance/`: the chance of gain, which is evidence and never a rating: no rating colours,
  and `ChanceMark.tsx` beside each time span. `StockChanceSection.tsx` is the section in the
  details of a stock. The rest is the page Chance model, `/chance`: `view.ts` is its state (time
  span) and the form of it in the URL, `ChanceSections.tsx` puts the page together:
  `CheckOnLaterYears.tsx` (the check per test year, and stated chances against what happened) with
  the names of `checkFigures.ts`, `BreakoutsTable.tsx`, `FitsTable.tsx`, `LoggedChances.tsx`.
- `features/scanner/chart/`: the price chart. `drawChart.ts` is the only user of
  `lightweight-charts`, which is loaded when the first stock is selected; its
  colours are in `chartColors.ts`. The levels of a plan are lines with names at their right end, and
  the price scale is widened to hold them.
- `components/`: shared pieces, among them `SignBadge.tsx` with `signTag.ts`, the badge of a sign
  (green, or red with a triangle: never by colour alone), `SignText.tsx`, its tooltip with what
  followed in the past, `ActiveSigns.tsx`, a list of signs with their names, `Notes.tsx`, the notes under every display of
  statistics, `PageSection.tsx`, a titled section of a page of statistics,
  `FilterSelect.tsx`, a choice among many or none, `FiguresOrReason.tsx`, a table or why there is none yet, and `LogSourceTag.tsx`, the mark of what a check on demand logged; `components/ui/` comes from shadcn/ui, without its
  shadows and with the colours of `index.css`.
- `lib/`: `format.ts` is how numbers, dates and times are written, with the same
  rounding as `rounded` in `stock_scanner/numeric.py`; `formatRating` adds decimals to a rating that
  would otherwise read as if it were on the other side of the limit from where on a strategy fits; `useUrlView.ts` keeps the state of a page and the URL
  in step; small hooks.
- `test/`: the fake API, and the stocks, the explanations, the backtest, the track record, what was
  learned, the chance of gain, the plans, the checks and the company profiles of the tests.
