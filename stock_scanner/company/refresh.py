"""Keeps the stored company figures up to date while downloading as little as possible."""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from stock_scanner.company.figures import extract_figures, reporting_periods, trimmed
from stock_scanner.company.provider import (
    CompanyDataError,
    CompanyDataProvider,
    KeyRefusedError,
    NoCompanyDataError,
)
from stock_scanner.config import CompanySettings
from stock_scanner.storage.company_store import CompanySnapshot, CompanyStore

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

    def failure(self, error: CompanyDataError) -> str | None:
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


@dataclass(frozen=True)
class RefreshReport:
    """Result of one run. Every requested ticker is counted once.

    Attributes:
        requested: Number of different tickers asked for.
        up_to_date: Tickers whose figures are recent enough.
        fetched: Tickers with a new snapshot.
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
    started = time.monotonic()
    wanted = list(dict.fromkeys(tickers))
    hopeless = {
        ticker
        for ticker, failure in store.failures().items()
        if failure.consecutive_failures >= settings.single_attempt_after_failures
    }
    stale = _stale_tickers(wanted, store.last_fetches(), hopeless, settings, now())
    up_to_date = len(wanted) - len(stale)
    logger.info("Company figures: %d tickers, %d up to date", len(wanted), up_to_date)

    counter = FailureCounter(settings.max_consecutive_failures)
    failed: dict[str, str] = {}
    fetched = 0
    abort_reason = None
    for ticker in stale:
        try:
            snapshot = _download(ticker, provider, settings, now, retry=ticker not in hopeless)
        except KeyRefusedError as error:
            abort_reason = str(error)
            break
        except CompanyDataError as error:
            abort_reason = counter.failure(error)
            logger.error("%s: no company figures, %s", ticker, error)
            store.add_failure(ticker, now(), str(error))
            failed[ticker] = str(error)
        else:
            store.add_snapshot(snapshot)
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
        logger.info("Company figures: %d fetched, %d failed", fetched, len(failed))
    else:
        logger.error("Company figures: aborted, %s", abort_reason)
    return report


def _stale_tickers(
    tickers: Sequence[str],
    last_fetches: dict[str, datetime],
    hopeless: set[str],
    settings: CompanySettings,
    moment: datetime,
) -> list[str]:
    """Return the tickers to download in their order."""
    limit = moment - timedelta(days=settings.refresh_after_days)
    never = datetime.min.replace(tzinfo=UTC)
    stale = [ticker for ticker in tickers if last_fetches.get(ticker, never) <= limit]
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
