"""Earnings dates and news of the stocks at the top of the ratings and of the held ones."""

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import timedelta

from stock_scanner.company.provider import (
    CompanyDataError,
    CompanyDataProvider,
    KeyRefusedError,
    NewsGap,
)
from stock_scanner.company.refresh import Clock, FailureCounter, ProgressCallback, utc_now
from stock_scanner.config import CompanySettings
from stock_scanner.scan import ScanResult, sort_rows
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.strategies import ListOrder, Strategy

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EnrichReport:
    """Result of one run.

    Attributes:
        calendar_entries: Entries of the calendar of the whole market; None if it failed or was
            not asked for.
        calendar_error: Why it failed; None if it did not.
        tickers: The tickers asked for.
        completed: Tickers whose earnings dates and news were both fetched, also if some of
            the news may be missing.
        new_items: News items that were not stored before.
        failed: Tickers of which a part failed, with the reason. The other part is stored.
        news_gaps: What may be missing in the news, for tickers where something may be. The rest
            is stored.
        abort_reason: Why the run stopped early; None if it did not.
    """

    calendar_entries: int | None
    calendar_error: str | None
    tickers: list[str]
    completed: int
    new_items: int
    failed: dict[str, str]
    news_gaps: dict[str, NewsGap]
    abort_reason: str | None

    @property
    def unsuccessful(self) -> bool:
        """Whether the run was aborted or left out the calendar of the whole market."""
        return self.abort_reason is not None or self.calendar_error is not None


def select_top_stocks(scan: ScanResult, top: int) -> list[str]:
    """Return the tickers of the `top` stocks of each strategy, without duplicates.

    That is between `top` and three times as many. `sort_rows` decides between equal ratings, as
    in every list of the scan.
    """
    best = [
        row.ticker
        for strategy in Strategy
        for row in sort_rows(scan.rows, ListOrder(strategy))[:top]
    ]
    return list(dict.fromkeys(best))


def stocks_to_enrich(scan: ScanResult, top: int, held: Iterable[str]) -> list[str]:
    """Return the stocks that a run gets earnings dates and news of: the held ones, then the top.

    The held ones come first, so that they are not the ones that a run which stops early leaves
    out.
    """
    return list(dict.fromkeys([*held, *select_top_stocks(scan, top)]))


def stocks_to_explain(scan: ScanResult, top: int, held: Iterable[str]) -> list[str]:
    """Return the stocks that a run explains: like `stocks_to_enrich`, those with a rating."""
    rated = {row.ticker for row in scan.rated}
    return [ticker for ticker in stocks_to_enrich(scan, top, held) if ticker in rated]


def enrich_stocks(
    tickers: Sequence[str],
    provider: CompanyDataProvider,
    store: CompanyStore,
    settings: CompanySettings,
    *,
    now: Clock = utc_now,
    on_progress: ProgressCallback | None = None,
    market_calendar: bool = True,
    news_days: int | None = None,
) -> EnrichReport:
    """Fetch and store the calendar of the whole market, then earnings dates and news.

    Args:
        tickers: Canonical tickers; duplicates are ignored.
        provider: Source of the dates and news.
        store: Where they are kept.
        settings: How far to look ahead and back, and when to give up.
        now: Returns the current time.
        on_progress: Called after every ticker with the finished and total tickers.
        market_calendar: Whether to fetch the calendar of the whole market too.
        news_days: How far back the news goes; `[company.enrich] news_days` if omitted.
    """
    wanted = list(dict.fromkeys(tickers))
    today = now().date()
    news_start = today - timedelta(days=news_days or settings.enrich.news_days)

    def add_dates(days: int, ticker: str | None = None) -> int:
        end = today + timedelta(days=days)
        dates = provider.fetch_earnings_dates(today, end, ticker)
        store.add_earnings_dates(dates, now(), today, end, ticker)
        return len(dates)

    def add_news(ticker: str) -> int:
        news = provider.fetch_news(ticker, news_start, today)
        if news.gap is not None:
            news_gaps[ticker] = news.gap
        return store.add_news(ticker, news.items, now())

    counter = FailureCounter(settings.max_consecutive_failures)
    calendar_entries = None
    calendar_error = None
    failed: dict[str, str] = {}
    news_gaps: dict[str, NewsGap] = {}
    completed = new_items = 0
    abort_reason = None

    def attempt(step: Callable[[], int]) -> tuple[int | None, str | None]:
        """Run one step; return its result, or None and the reason of the failure."""
        nonlocal abort_reason
        try:
            result = step()
        except KeyRefusedError as error:
            abort_reason = str(error)
            return None, abort_reason
        except CompanyDataError as error:
            abort_reason = counter.failure(error)
            return None, str(error)
        counter.success()
        return result, None

    # The dates of the single stocks come later, because the newest fetch counts.
    if market_calendar:
        calendar_entries, calendar_error = attempt(lambda: add_dates(settings.enrich.calendar_days))
    for done, ticker in enumerate(wanted, start=1):
        if abort_reason is not None:
            break
        _, problem = attempt(lambda ticker=ticker: add_dates(settings.enrich.earnings_days, ticker))
        if abort_reason is None:
            added, news_problem = attempt(lambda ticker=ticker: add_news(ticker))
            new_items += added or 0
            problem = problem or news_problem
        if problem is None:
            completed += 1
        else:
            logger.error("%s: earnings dates or news failed, %s", ticker, problem)
            failed[ticker] = problem
        if on_progress is not None:
            on_progress(done, len(wanted))
    return EnrichReport(
        calendar_entries=calendar_entries,
        calendar_error=calendar_error,
        tickers=wanted,
        completed=completed,
        new_items=new_items,
        failed=failed,
        news_gaps=news_gaps,
        abort_reason=abort_reason,
    )
