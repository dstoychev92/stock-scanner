# Stock scanner

A personal desktop tool that scans many stocks once a day and lists the ones
that look like a good company at a good moment to buy. For each candidate it
shows why it qualifies now, what happened after similar setups in the past, and
what would invalidate the setup.

It is a research aid, not financial advice and not a prediction engine. It does
not connect to a broker and places no orders.

## Status

In development, built in stages, one pull request per stage.
[PROGRESS.md](PROGRESS.md) records what is done and what comes next. Stage 1
(price download and cache) is done.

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

## Planned stack

Python 3.11+, pandas, numpy, SQLite or Parquet for the local cache, Streamlit
with Plotly for the UI, pytest and ruff. Daily prices from yfinance; news,
earnings dates and fundamentals from Finnhub; explanations from the Anthropic
API. API keys go in a local `.env` file that is never committed.
