# Stock scanner

A personal desktop tool that scans many stocks once a day and lists the ones
that look like a good company at a good moment to buy. For each candidate it
shows why it qualifies now, what happened after similar setups in the past, and
what would invalidate the setup.

It is a research aid, not financial advice and not a prediction engine. It does
not connect to a broker and places no orders.

## Status

In development, built in stages, one pull request per stage. `PROGRESS.md`
(added with stage 1) records what is done and what comes next.

## Documents

- [stock-scanner-brief.md](stock-scanner-brief.md): the specification.
- [CLAUDE.md](CLAUDE.md): working rules and code standards.

## Planned stack

Python 3.11+, pandas, numpy, SQLite or Parquet for the local cache, Streamlit
with Plotly for the UI, pytest and ruff. Daily prices from yfinance; news,
earnings dates and fundamentals from Finnhub; explanations from the Anthropic
API. API keys go in a local `.env` file that is never committed.
