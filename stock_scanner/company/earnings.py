"""When the companies of a scan report earnings next, counted in sessions."""

from collections.abc import Iterable
from datetime import date

from stock_scanner.config import ScanSettings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.scan import NextEarnings
from stock_scanner.storage.company_store import CompanyStore


def next_earnings(
    store: CompanyStore,
    tickers: Iterable[str],
    scan_date: date,
    settings: ScanSettings,
    calendar: MarketCalendar,
) -> dict[str, NextEarnings]:
    """Return the next known earnings date of every ticker, from the session after a scan date.

    Args:
        store: Holds the earnings dates.
        tickers: Canonical tickers.
        scan_date: The date of the scan. The session after it is one session away.
        settings: Up to how many sessions a report counts as soon.
        calendar: The sessions of the exchange.
    """
    first = calendar.next_session(scan_date)
    result = {}
    for ticker in tickers:
        entry = store.next_earnings(ticker, first)
        if entry is None:
            result[ticker] = NextEarnings(date=None, sessions=None, soon=False)
            continue
        sessions = len(calendar.sessions_between(first, entry.date))
        result[ticker] = NextEarnings(entry.date, sessions, sessions <= settings.earnings_sessions)
    return result
