"""Keeps stored company data up to date while downloading as little as possible.

`refresh_stale` has the rules, which the company figures here and the company profiles in
`stock_scanner/company/profiles.py` share.
"""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from stock_scanner.company.figures import extract_figures, reporting_periods, trimmed
from stock_scanner.company.provider import (
    CompanyDataError,
    CompanyDataProvider,
    KeyRefusedError,
    NoCompanyDataError,
)
from stock_scanner.config import CompanySettings
from stock_scanner.storage.company_store import CompanySnapshot, CompanyStore
from stock_scanner.storage.download_log import FetchFailure

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int], None]
Clock = Callable[[], datetime]


def utc_now() -> datetime:
    """Return the current time."""
    return datetime.now(UTC)


class FailureCounter:
    """Decides when failures mean that a run cannot go on."""

    def __init__(self, limit: int) -> None:
        """Allow fewer than `limit` failures in a row."""
        self._limit = limit
        self._in_a_row = 0

    def success(self) -> None:
        """Note that the provider answered."""
        self._in_a_row = 0

    def failure(self, error: Exception) -> str | None:
        """Note a failure; return why the run must stop, or None if it can go on.

        "No data" is an answer, so it does not count.
        """
        if isinstance(error, NoCompanyDataError):
            self.success()
            return None
        self._in_a_row += 1
        if self._in_a_row >= self._limit:
            return f"{self._in_a_row} failures in a row, the last one: {error}"
        return None


class DownloadRecord(Protocol):
    """A store that knows when something was downloaded per ticker, and what failed."""

    def last_fetches(self) -> dict[str, datetime]:
        """Return when the last successful download of every ticker was."""
        ...

    def failures(self) -> dict[str, FetchFailure]:
        """Return the tickers whose last download failed."""
        ...

    def add_failure(self, ticker: str, failed_at: datetime, reason: str) -> None:
        """Record that a download failed."""
        ...


@dataclass(frozen=True)
class RefreshReport:
    """Result of one run. Every requested ticker is counted once.

    Attributes:
        requested: Number of different tickers asked for.
        up_to_date: Tickers whose stored data is recent enough.
        fetched: Tickers with new data.
        failed: Failed tickers with the reason.
        not_attempted: Tickers that were not tried because the run was aborted.
        abort_reason: Why the run stopped early; None if it did not.
        duration_seconds: Duration of the run.
    """

    requested: int
    up_to_date: int
    fetched: int
    failed: dict[str, str]
    not_attempted: list[str]
    abort_reason: str | None
    duration_seconds: float

    @property
    def unsuccessful(self) -> bool:
        """Whether the run was aborted or had nothing but failures."""
        all_failed = bool(self.failed) and len(self.failed) == self.requested
        return self.abort_reason is not None or all_failed


def refresh_figures(
    tickers: Sequence[str],
    provider: CompanyDataProvider,
    store: CompanyStore,
    settings: CompanySettings,
    *,
    now: Clock = utc_now,
    on_progress: ProgressCallback | None = None,
) -> RefreshReport:
    """Download the figures of all tickers whose stored ones are missing or old.

    Tickers without figures come first, then the oldest; those that failed several times
    in a row come last and get a single attempt. Every ticker is stored at once, so a run
    that is interrupted goes on where it stopped when it is started again.

    Args:
        tickers: Canonical tickers; duplicates are ignored.
        provider: Source of the figures.
        store: Where they are kept.
        settings: When figures are old, and when to give up.
        now: Returns the current time.
        on_progress: Called after every ticker with the finished and total tickers.
    """

    def download(ticker: str, *, retry: bool) -> None:
        store.add_snapshot(_download(ticker, provider, settings, now, retry=retry))

    return refresh_stale(
        "company figures",
        tickers,
        store,
        download,
        settings,
        refresh_after_days=settings.refresh_after_days,
        now=now,
        on_progress=on_progress,
    )


def refresh_stale(
    what: str,
    tickers: Sequence[str],
    record: DownloadRecord,
    download: Callable[..., None],
    settings: CompanySettings,
    *,
    refresh_after_days: int,
    now: Clock,
    on_progress: ProgressCallback | None = None,
) -> RefreshReport:
    """Download something for all tickers for which it is missing or old.

    The order of the tickers, the single attempt and the end of a run are as `refresh_figures`
    describes them.

    Args:
        what: What is downloaded, in the plural, for the log.
        tickers: Canonical tickers; duplicates are ignored.
        record: Knows the earlier downloads and keeps the failures.
        download: Called as `download(ticker, retry=...)`: fetches and stores the data of one
            ticker, or raises a `CompanyDataError`.
        settings: When to give up, and when a ticker gets a single attempt.
        refresh_after_days: Data at least this old is downloaded again.
        now: Returns the current time.
        on_progress: Called after every ticker with the finished and total tickers.
    """
    started = time.monotonic()
    title = what.capitalize()
    wanted = list(dict.fromkeys(tickers))
    hopeless = {
        ticker
        for ticker, failure in record.failures().items()
        if failure.consecutive_failures >= settings.single_attempt_after_failures
    }
    stale = _stale_tickers(wanted, record.last_fetches(), hopeless, refresh_after_days, now())
    up_to_date = len(wanted) - len(stale)
    logger.info("%s: %d tickers, %d up to date", title, len(wanted), up_to_date)

    counter = FailureCounter(settings.max_consecutive_failures)
    failed: dict[str, str] = {}
    fetched = 0
    abort_reason = None
    for ticker in stale:
        try:
            download(ticker, retry=ticker not in hopeless)
        except KeyRefusedError as error:
            abort_reason = str(error)
            break
        except CompanyDataError as error:
            abort_reason = counter.failure(error)
            logger.error("%s: no %s, %s", ticker, what, error)
            record.add_failure(ticker, now(), str(error))
            failed[ticker] = str(error)
        else:
            counter.success()
            fetched += 1
        if on_progress is not None:
            on_progress(up_to_date + fetched + len(failed), len(wanted))
        if abort_reason is not None:
            break

    report = RefreshReport(
        requested=len(wanted),
        up_to_date=up_to_date,
        fetched=fetched,
        failed=failed,
        not_attempted=stale[fetched + len(failed) :],
        abort_reason=abort_reason,
        duration_seconds=time.monotonic() - started,
    )
    if abort_reason is None:
        logger.info("%s: %d fetched, %d failed", title, fetched, len(failed))
    else:
        logger.error("%s: aborted, %s", title, abort_reason)
    return report


def is_due(fetched_at: datetime | None, refresh_after_days: int, moment: datetime) -> bool:
    """Return whether something is to be downloaded: it never was, or too long ago."""
    return fetched_at is None or moment - fetched_at >= timedelta(days=refresh_after_days)


def _stale_tickers(
    tickers: Sequence[str],
    last_fetches: dict[str, datetime],
    hopeless: set[str],
    refresh_after_days: int,
    moment: datetime,
) -> list[str]:
    """Return the tickers to download in their order."""
    never = datetime.min.replace(tzinfo=UTC)
    stale = [
        ticker for ticker in tickers if is_due(last_fetches.get(ticker), refresh_after_days, moment)
    ]
    return sorted(stale, key=lambda ticker: (ticker in hopeless, last_fetches.get(ticker, never)))


def _download(
    ticker: str,
    provider: CompanyDataProvider,
    settings: CompanySettings,
    now: Clock,
    *,
    retry: bool,
) -> CompanySnapshot:
    fundamentals = trimmed(provider.fetch_fundamentals(ticker, retry=retry), settings.figures)
    return CompanySnapshot(
        ticker=ticker,
        fetched_at=now(),
        periods=reporting_periods(fundamentals),
        figures=extract_figures(fundamentals, settings.figures),
        fundamentals=fundamentals,
    )
