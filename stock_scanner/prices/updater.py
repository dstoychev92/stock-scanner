"""Keeps the price cache up to date while downloading as little as possible."""

import logging
import time
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date

import pandas as pd

from stock_scanner.config import PriceSettings
from stock_scanner.prices.provider import PriceBatch, PriceProvider, PriceProviderError
from stock_scanner.prices.store import PriceStore, RunCounts, TickerStatus

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int], None]

_ACTIONS = ["dividend", "split_ratio"]
_ADJUSTED_PRICES = ["close", "adj_close"]


@dataclass(frozen=True)
class UpdateReport:
    """Result of one update run.

    Every requested ticker is counted once: up to date, updated, fully refetched
    or failed.

    Attributes:
        target_session: The session the cache was brought up to.
        requested: Number of different tickers asked for.
        up_to_date: Tickers that needed no download.
        updated: Tickers that got new bars, first downloads included.
        refetched: Cached tickers whose whole history was downloaded again.
        failed: Failed tickers with the reason.
        behind: Tickers downloaded without error whose newest bar is still older
            than the target session, with that bar's date. They are also counted
            as updated or refetched.
        rows_written: Bars written, revised ones included.
        provider_requests: Calls made to the price provider, retries included.
        duration_seconds: Duration of the run.
    """

    target_session: date
    requested: int
    up_to_date: int
    updated: int
    refetched: int
    failed: dict[str, str]
    behind: dict[str, date]
    rows_written: int
    provider_requests: int
    duration_seconds: float


def update_prices(
    tickers: Sequence[str],
    provider: PriceProvider,
    store: PriceStore,
    settings: PriceSettings,
    target_session: date,
    *,
    sleep: Callable[[float], None] = time.sleep,
    on_progress: ProgressCallback | None = None,
) -> UpdateReport:
    """Bring the cached history of all tickers up to `target_session`.

    Only missing sessions are downloaded. The last cached session is requested
    again as a check: if its prices changed, or a dividend or split has happened,
    the ticker's whole history is downloaded again, because adjusted prices change
    backwards. A ticker that fails keeps its cached bars.

    Args:
        tickers: Canonical tickers; duplicates are ignored.
        provider: Source of the bars.
        store: The price cache.
        settings: Price download settings.
        target_session: Latest closed session. Later bars are never stored.
        sleep: Called with the seconds to wait between requests.
        on_progress: Called after every batch with the finished and total tickers.
    """
    run = _UpdateRun(provider, store, settings, target_session, sleep, on_progress)
    return run.execute(list(dict.fromkeys(tickers)))


class _UpdateRun:
    """State of a single update run."""

    def __init__(
        self,
        provider: PriceProvider,
        store: PriceStore,
        settings: PriceSettings,
        target_session: date,
        sleep: Callable[[float], None],
        on_progress: ProgressCallback | None,
    ) -> None:
        self._provider = provider
        self._store = store
        self._settings = settings
        self._target = target_session
        self._sleep = sleep
        self._on_progress = on_progress
        self._history_start = _years_before(target_session, settings.history_years)

        self._total = 0
        self._up_to_date = 0
        self._updated = 0
        self._refetched = 0
        self._rows_written = 0
        self._requests = 0
        self._failed: dict[str, str] = {}
        self._behind: dict[str, date] = {}
        self._cached: set[str] = set()
        self._refetch: list[str] = []
        self._pause_due = False

    def execute(self, tickers: list[str]) -> UpdateReport:
        """Plan and run all downloads, then record and return the result."""
        started = time.monotonic()
        self._total = len(tickers)
        run_id = self._store.start_run(self._target, self._total)

        full, incremental = self._plan(tickers)
        logger.info(
            "Price update to %s: %d tickers, %d up to date, %d incremental, %d full history",
            self._target,
            self._total,
            self._up_to_date,
            sum(map(len, incremental.values())),
            len(full),
        )
        self._download(incremental, self._store_increment)
        # Full downloads come last: the incremental ones add tickers to them.
        self._download({self._history_start: full + self._refetch}, self._store_history)

        counts = RunCounts(
            up_to_date=self._up_to_date,
            updated=self._updated,
            refetched=self._refetched,
            failed=len(self._failed),
            rows_written=self._rows_written,
        )
        self._store.finish_run(run_id, counts)
        if self._behind:
            logger.warning(
                "%d tickers have no bar for %s yet, for example %s",
                len(self._behind),
                self._target,
                next(iter(self._behind)),
            )
        logger.info("Price update finished: %s", counts)
        return UpdateReport(
            target_session=self._target,
            requested=self._total,
            up_to_date=self._up_to_date,
            updated=self._updated,
            refetched=self._refetched,
            failed=self._failed,
            behind=self._behind,
            rows_written=self._rows_written,
            provider_requests=self._requests,
            duration_seconds=time.monotonic() - started,
        )

    def _plan(self, tickers: list[str]) -> tuple[list[str], dict[date, list[str]]]:
        """Split tickers into full downloads and increments grouped by start date."""
        statuses = self._store.statuses()
        full: list[str] = []
        incremental: dict[date, list[str]] = defaultdict(list)
        for ticker in tickers:
            status = statuses.get(ticker)
            if status is None or status.last_date is None:
                full.append(ticker)
                continue
            self._cached.add(ticker)
            if self._needs_deeper_history(status):
                full.append(ticker)
            elif status.last_date >= self._target:
                self._up_to_date += 1
            else:
                incremental[status.last_date].append(ticker)
        return full, incremental

    def _needs_deeper_history(self, status: TickerStatus) -> bool:
        requested = status.history_start_requested
        return requested is None or self._history_start < requested

    # Downloading

    def _download(
        self,
        tickers_by_start: dict[date, list[str]],
        handle: Callable[[str, pd.DataFrame], None],
    ) -> None:
        """Download all tickers and pass each one's bars to `handle`.

        Tickers missing from a successful batch are tried again in later rounds.
        """
        pending = tickers_by_start
        errors: dict[str, str] = {}
        max_attempts = self._settings.retry.max_attempts
        for attempt in range(1, max_attempts + 1):
            missing: dict[date, list[str]] = defaultdict(list)
            for start, batch in self._batches(pending):
                result = self._fetch_with_retry(batch, start)
                if result is not None:
                    for ticker in batch:
                        bars = self._usable_bars(result, ticker)
                        if bars is None:
                            missing[start].append(ticker)
                            errors[ticker] = result.errors.get(ticker, "no data returned")
                        else:
                            handle(ticker, bars)
                self._report_progress()
            pending = missing
            if not pending:
                return
            if attempt < max_attempts:
                names = [ticker for tickers in pending.values() for ticker in tickers]
                example = f"{names[0]}: {errors[names[0]]}"
                self._back_off(attempt, f"{len(names)} tickers missing, for example {example}")
        for tickers in pending.values():
            for ticker in tickers:
                self._fail(ticker, errors[ticker])
        self._report_progress()

    def _batches(self, tickers_by_start: dict[date, list[str]]) -> Iterator[tuple[date, list[str]]]:
        size = self._settings.batch_size
        for start, tickers in tickers_by_start.items():
            for first in range(0, len(tickers), size):
                yield start, tickers[first : first + size]

    def _fetch_with_retry(self, batch: list[str], start: date) -> PriceBatch | None:
        """Fetch one batch; after the last failed attempt mark its tickers failed."""
        max_attempts = self._settings.retry.max_attempts
        for attempt in range(1, max_attempts + 1):
            if self._pause_due:
                self._sleep(self._settings.batch_delay_seconds)
            self._pause_due = True
            self._requests += 1
            try:
                return self._provider.fetch_daily(batch, start, self._target)
            except PriceProviderError as error:
                if attempt == max_attempts:
                    for ticker in batch:
                        self._fail(ticker, str(error))
                else:
                    self._back_off(attempt, str(error))
        return None

    def _back_off(self, retry: int, reason: str) -> None:
        delay = self._settings.retry.delay_before_retry(retry)
        logger.warning("Retry %d in %.0f s: %s", retry, delay, reason)
        self._sleep(delay)
        self._pause_due = False

    def _usable_bars(self, result: PriceBatch, ticker: str) -> pd.DataFrame | None:
        """Return the ticker's bars up to the target session, or None without any."""
        bars = result.bars.get(ticker)
        if bars is None:
            return None
        bars = bars[bars.index <= pd.Timestamp(self._target)]
        return None if bars.empty else bars

    # Storing

    def _store_increment(self, ticker: str, bars: pd.DataFrame) -> None:
        if self._history_changed(ticker, bars):
            self._refetch.append(ticker)
            return
        self._rows_written += self._store.upsert_bars(ticker, bars)
        self._updated += 1
        self._note_if_behind(ticker, bars)

    def _store_history(self, ticker: str, bars: pd.DataFrame) -> None:
        self._rows_written += self._store.replace_history(ticker, bars, self._history_start)
        if ticker in self._cached:
            self._refetched += 1
        else:
            self._updated += 1
        self._note_if_behind(ticker, bars)

    def _history_changed(self, ticker: str, bars: pd.DataFrame) -> bool:
        """Return whether the cached history no longer matches the provider's.

        True if there is an action after the last cached session, or if that session
        itself now has other prices or other actions, or is gone.
        """
        cached = self._store.last_bar(ticker)
        if cached.name not in bars.index:
            reason = "last cached session is missing from the new data"
        elif bars.loc[bars.index > cached.name, _ACTIONS].any(axis=None):
            reason = "new dividend or split"
        elif (bars.loc[cached.name, _ACTIONS] != cached[_ACTIONS]).any():
            reason = "dividend or split added to the last cached session"
        elif self._prices_differ(bars.loc[cached.name], cached):
            reason = "prices of the last cached session changed"
        else:
            return False
        logger.info("%s: downloading the full history again, %s", ticker, reason)
        return True

    def _prices_differ(self, new: pd.Series, cached: pd.Series) -> bool:
        old = cached[_ADJUSTED_PRICES]
        difference = (new[_ADJUSTED_PRICES] - old).abs()
        return bool((difference > self._settings.adjustment_tolerance * old.abs()).any())

    def _note_if_behind(self, ticker: str, bars: pd.DataFrame) -> None:
        last = bars.index[-1].date()
        if last < self._target:
            self._behind[ticker] = last

    def _fail(self, ticker: str, reason: str) -> None:
        logger.error("%s: download failed, %s", ticker, reason)
        self._store.record_failure(ticker, reason)
        self._failed[ticker] = reason

    def _report_progress(self) -> None:
        if self._on_progress is not None:
            done = self._up_to_date + self._updated + self._refetched + len(self._failed)
            self._on_progress(done, self._total)


def _years_before(day: date, years: int) -> date:
    return (pd.Timestamp(day) - pd.DateOffset(years=years)).date()
