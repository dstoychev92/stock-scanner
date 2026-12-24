# Stock scanner

A personal desktop tool that scans many stocks once a day and lists the ones
that look like a good company at a good moment to buy. For each candidate it
shows why it qualifies now, what happened after similar setups in the past, and
what would invalidate the setup.

It is a research aid, not financial advice and not a prediction engine. It does
not connect to a broker and places no orders.

## Status

In development, built in stages, one pull request per stage.
[PROGRESS.md](PROGRESS.md) records what is done and what comes next. Stages 1 to 5
(prices, signals and ratings, backtest, company data, written explanations) are done; stage 6
(history log and track record) is in progress.

## Quick start

```
uv sync
uv run python -m stock_scanner.cli prices update
uv run python -m stock_scanner.cli prices status
```

The first run downloads ten years of daily prices for about 1,500 US stocks
into `data/prices.sqlite` (about 270 MB, a minute or two). Later runs download
only the new sessions. More commands are listed in [CLAUDE.md](CLAUDE.md).

## Documents

- [stock-scanner-brief.md](stock-scanner-brief.md): the specification.
- [CLAUDE.md](CLAUDE.md): working rules and code standards.

## Stack

Python 3.11+ with pandas and numpy for all calculation, SQLite for the local
cache and the app's records, and a thin local FastAPI layer. The screens are a
React + TypeScript app in `web/` (Vite, Tailwind, shadcn/ui). pytest and ruff
on the Python side, Vitest, ESLint and Prettier on the web side. Daily prices
and company profiles from yfinance; news, earnings dates and fundamentals from
Finnhub; explanations from the Anthropic API. API keys go in a local `.env` file that is never
committed.

## Running the app

```
uv sync
cd web && pnpm install && pnpm build && cd ..
uv run python -m stock_scanner.cli scan run
uv run python -m stock_scanner.cli app
```

The app listens on this computer only (http://127.0.0.1:8321).

The last step of `scan run` writes an explanation for each top stock. By default these are
samples written by code, marked as such, and cost nothing. No AI model is asked unless
`provider = "anthropic"` is set in `[explain]`. In the app, select a stock with the tag `SAMPLE`
or `AI` to read its explanation; the filter "With explanation" lists only these stocks.

```
uv run python -m stock_scanner.cli explain run                   # write the missing ones for the latest scan
uv run python -m stock_scanner.cli explain show --tickers "AAPL" # read one
uv run python -m stock_scanner.cli explain status                # who writes them and what they cost
```

Every `scan run` also logs what the app said about its top stocks, and fills in what the price
did 5, 20 and 60 sessions later. Entries are never changed or deleted.
The page "Track record" of the app shows how good the outlooks were, beside the base rates
alone; the section "History" in the details of a stock shows what was logged about it. The first
results appear five sessions after the first logged scan.

```
uv run python -m stock_scanner.cli history show --tickers "AAPL" # what was said, and what happened
uv run python -m stock_scanner.cli history status                # how much is logged, what is awaited
uv run python -m stock_scanner.cli track show                    # how good the outlooks were
```

In the app, type any US ticker into the box in the header, or select a stock and click "Check
stock". The page about it shows the recent news, how the price reacted, an outlook beside its
base rate and what to watch. Only a click starts a check; opening the page shows the stored one.
