"""What the price cache holds, and which tickers look incomplete."""

from collections import Counter
from dataclasses import dataclass
from datetime import date

from stock_scanner.prices.store import PriceStore


@dataclass(frozen=True)
class TickerCoverage:
    """The cached date range of one ticker."""

    ticker: str
    first_date: date
    last_date: date
    rows: int


@dataclass(frozen=True)
class CacheCoverage:
    """Summary of the cache. The dates are None if it is empty.

    Attributes:
        tickers: Every ticker with cached bars, by name.
        total_rows: Number of cached bars.
        first_date: Oldest cached bar of any ticker.
        last_date: Newest cached bar of any ticker.
        common_last_date: The newest-bar date that most tickers share; the later
            one if two dates are equally common.
        at_common_date: Number of tickers that share it.
        stale: Tickers whose newest bar is older than that, oldest first.
        thin: Tickers with fewer bars than the given minimum, fewest first.
    """

    tickers: list[TickerCoverage]
    total_rows: int
    first_date: date | None
    last_date: date | None
    common_last_date: date | None
    at_common_date: int
    stale: list[TickerCoverage]
    thin: list[TickerCoverage]


def cache_coverage(store: PriceStore, thin_history_rows: int) -> CacheCoverage:
    """Summarise the cache; fewer than `thin_history_rows` bars count as thin."""
    rows = store.row_counts()
    tickers = [
        TickerCoverage(status.ticker, status.first_date, status.last_date, rows[status.ticker])
        for status in store.statuses().values()
        if status.first_date and status.last_date
    ]
    counts = Counter(entry.last_date for entry in tickers)
    common, at_common = max(counts.items(), key=lambda item: (item[1], item[0]), default=(None, 0))
    return CacheCoverage(
        tickers=tickers,
        total_rows=sum(entry.rows for entry in tickers),
        first_date=min((entry.first_date for entry in tickers), default=None),
        last_date=max((entry.last_date for entry in tickers), default=None),
        common_last_date=common,
        at_common_date=at_common,
        stale=sorted(
            (entry for entry in tickers if common and entry.last_date < common),
            key=lambda entry: (entry.last_date, entry.ticker),
        ),
        thin=sorted(
            (entry for entry in tickers if entry.rows < thin_history_rows),
            key=lambda entry: (entry.rows, entry.ticker),
        ),
    )
