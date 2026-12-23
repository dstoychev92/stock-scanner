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
  what the Python modules compute.
- No AI model in the scan, enrich or backtest steps. Signals and statistics are
  computed in code so they are exact and repeatable.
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

uv run python -m stock_scanner.cli prices update      # download missing sessions
    --preset NAME               # another preset than the configured one
    --limit N                   # only the first N stocks of the preset
    --tickers "AAPL,BRK.B,^VIX" # exactly these, without the reference tickers
uv run python -m stock_scanner.cli prices status      # what is cached, stale, thin, failing
    --tickers "AAPL,SPY"        # list these tickers one by one
uv run python -m stock_scanner.cli universe refresh   # update the index member lists
    --index NAME                # only this index
uv run python -m stock_scanner.cli signals show       # current signals and values
    --tickers "AAPL,JPM"        # required; computes the whole preset, about 30 seconds
uv run python -m stock_scanner.cli scan run           # update prices, rate all stocks, store the result
    --preset NAME               # another preset than the configured one
    --no-update                 # use the cached prices as they are
uv run python -m stock_scanner.cli scan show          # the latest stored scan as a table
    --top N                     # number of stocks
    --sort best_entry           # or all_groups (the default)
    --date YYYY-MM-DD           # the newest scan of that date
```

## Module map

- `config/defaults.toml`: every setting. `config/settings.local.toml` (not
  committed) overrides single values.
- `stock_scanner/config.py`: loads and validates the settings.
- `stock_scanner/market_calendar.py`: trading sessions; the only user of
  `exchange_calendars`.
- `stock_scanner/universe.py`: presets, member lists, canonical ticker form
  (`BRK.B`). The lists are in `stock_scanner/resources/universes/`.
- `stock_scanner/universe_refresh.py`: downloads and checks the member lists.
- `stock_scanner/prices/provider.py`: the price source interface.
- `stock_scanner/prices/yfinance_provider.py`: Yahoo adapter; the only user of
  `yfinance`.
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
  swing points, weekly averages. Pure functions; periods are arguments.
- `stock_scanner/eligibility.py`: the universe filters per day, and which of
  them a ticker fails.
- `stock_scanner/signals/definitions.py`: the registry of signals: id, group,
  name, description.
- `stock_scanner/signals/rules.py`: one function per signal.
- `stock_scanner/signals/engine.py`: all signals of one ticker or of the whole
  universe, for every day of the history. No look-ahead: a value on a day uses
  only bars up to that day; `tests/test_universe_signals.py` checks it.
- `stock_scanner/logging_setup.py`: console and rotating log file.
- `stock_scanner/cli.py`: argument parsing and printing only.
