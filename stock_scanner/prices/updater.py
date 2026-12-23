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
SessionLookup = Callable[[date, date], list[date]]

_ACTIONS = ["dividend", "split_ratio"]
_ADJUSTED_PRICES = ["close", "adj_close"]


@dataclass(frozen=True)
class UpdateReport:
    """Result of one update run.

    Every requested ticker is counted once: up to date, updated, fully refetched,
    failed or not attempted.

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
        aborted: Whether the run stopped early because the provider was down.
        not_attempted: Tickers whose download, or repeated full download, was never
            tried because the run was aborted.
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
    aborted: bool
    not_attempted: list[str]
    rows_written: int
    provider_requests: int
    duration_seconds: float

    @property
    def at_target_session(self) -> int:
        """Number of requested tickers whose cache includes the target session."""
        return self.up_to_date + self.updated + self.refetched - len(self.behind)

    @property
    def unsuccessful(self) -> bool:
        """Whether the provider was down or had none of the requested tickers."""
        all_failed = bool(self.failed) and len(self.failed) == self.requested
        return self.aborted or all_failed


def update_prices(
    tickers: Sequence[str],
    provider: PriceProvider,
    store: PriceStore,
    settings: PriceSettings,
    target_session: date,
    *,
    sessions_between: SessionLookup,
    sleep: Callable[[float], None] = time.sleep,
    on_progress: ProgressCallback | None = None,
) -> UpdateReport:
    """Bring the cached history of all tickers up to `target_session`.

    Only missing sessions are downloaded. The last cached session is requested
    again as a check: if its prices changed, or a dividend or split has happened,
    the ticker's whole history is downloaded again, because adjusted prices change
    backwards. A ticker that fails keeps its cached bars.

    If a recent session is missing from the data while a later one is there, only the
    bars before the gap are stored, so that the next run asks for the session again.

    Args:
        tickers: Canonical tickers; duplicates are ignored.
        provider: Source of the bars.
        store: The price cache.
        settings: Price download settings.
        target_session: Latest closed session. Later bars are never stored.
        sessions_between: Returns the exchange sessions between two dates, both
            inclusive.
        sleep: Called with the seconds to wait between requests.
        on_progress: Called after every batch with the finished and total tickers.
    """
    history_start = _years_before(target_session, settings.history_years)
    sessions = pd.DatetimeIndex(sessions_between(history_start, target_session))
    run = _UpdateRun(
        provider, store, settings, target_session, history_start, sessions, sleep, on_progress
    )
    return run.execute(list(dict.fromkeys(tickers)))


class _UpdateRun:
    """State of a single update run."""

    def __init__(
        self,
        provider: PriceProvider,
        store: PriceStore,
        settings: PriceSettings,
        target_session: date,
        history_start: date,
        sessions: pd.DatetimeIndex,
        sleep: Callable[[float], None],
        on_progress: ProgressCallback | None,
    ) -> None:
        self._provider = provider
        self._store = store
        self._settings = settings
        self._target = target_session
        self._sleep = sleep
        self._on_progress = on_progress
        self._history_start = history_start
        self._sessions = sessions

        self._total = 0
        self._unsettled: dict[str, None] = {}
        self._up_to_date = 0
        self._updated = 0
        self._refetched = 0
        self._rows_written = 0
        self._requests = 0
        self._failed: dict[str, str] = {}
        self._behind: dict[str, date] = {}
        self._cached: dict[str, TickerStatus] = {}
        self._single_attempt: set[str] = set()
        self._refetch: list[str] = []
        self._pause_due = False
        self._failed_batches_in_a_row = 0
        self._aborted = False

    def execute(self, tickers: list[str]) -> UpdateReport:
        """Plan and run all downloads, then record and return the result."""
        started = time.monotonic()
        self._total = len(tickers)
        self._unsettled = dict.fromkeys(tickers)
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
            behind=len(self._behind),
            not_attempted=len(self._unsettled),
            rows_written=self._rows_written,
        )
        self._store.finish_run(run_id, counts, aborted=self._aborted)
        if self._behind:
            logger.warning(
                "%d tickers have no bar for %s yet, for example %s",
                len(self._behind),
                self._target,
                next(iter(self._behind)),
            )
        if self._aborted:
            logger.error(
                "Price update aborted after %d failed batches in a row: %s",
                self._failed_batches_in_a_row,
                counts,
            )
        else:
            logger.info("Price update finished: %s", counts)
        return UpdateReport(
            target_session=self._target,
            requested=self._total,
            up_to_date=self._up_to_date,
            updated=self._updated,
            refetched=self._refetched,
            failed=self._failed,
            behind=self._behind,
            aborted=self._aborted,
            not_attempted=list(self._unsettled),
            rows_written=self._rows_written,
            provider_requests=self._requests,
            duration_seconds=time.monotonic() - started,
        )

    def _plan(self, tickers: list[str]) -> tuple[list[str], dict[date, list[str]]]:
        """Split tickers into full downloads and increments grouped by start date."""
        statuses = self._store.statuses()
        full: list[str] = []
        incremental: dict[date, list[str]] = defaultdict(list)
        dead_after = self._settings.retry.single_attempt_after_failures
        for ticker in tickers:
            status = statuses.get(ticker)
            if status is not None and status.consecutive_failures >= dead_after:
                self._single_attempt.add(ticker)
            if status is None or status.last_date is None:
                full.append(ticker)
                continue
            self._cached[ticker] = status
            if self._needs_deeper_history(status):
                full.append(ticker)
            elif status.last_date >= self._target:
                self._up_to_date += 1
                self._settle(ticker)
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

        Tickers missing from a successful batch are tried again in later rounds,
        except those that have been missing for several runs.
        """
        pending = tickers_by_start
        errors: dict[str, str] = {}
        max_attempts = self._settings.retry.max_attempts
        for attempt in range(1, max_attempts + 1):
            missing: dict[date, list[str]] = defaultdict(list)
            for start, batch in self._batches(pending):
                if self._aborted:
                    break
                result = self._fetch_with_retry(batch, start)
                for ticker in batch:
                    errors.pop(ticker, None)
                    if result is None:
                        continue
                    bars = self._usable_bars(result, ticker)
                    if bars is not None:
                        handle(ticker, bars)
                        continue
                    reason = result.errors.get(ticker, "no data returned")
                    if ticker in self._single_attempt:
                        self._fail(ticker, reason, missing=True)
                    else:
                        missing[start].append(ticker)
                        errors[ticker] = reason
                self._report_progress()
            pending = missing
            if not pending or self._aborted:
                break
            if attempt < max_attempts:
                names = [ticker for tickers in pending.values() for ticker in tickers]
                example = f"{names[0]}: {errors[names[0]]}"
                self._back_off(attempt, f"{len(names)} tickers missing, for example {example}")
        for ticker, reason in errors.items():
            self._fail(ticker, reason, missing=True)
        if errors:
            self._report_progress()

    def _batches(self, tickers_by_start: dict[date, list[str]]) -> Iterator[tuple[date, list[str]]]:
        size = self._settings.batch_size
        for start, tickers in tickers_by_start.items():
            for first in range(0, len(tickers), size):
                yield start, tickers[first : first + size]

    def _fetch_with_retry(self, batch: list[str], start: date) -> PriceBatch | None:
        """Fetch one batch; after the last failed attempt mark its tickers failed.

        Too many such batches in a row abort the run.
        """
        max_attempts = self._settings.retry.max_attempts
        for attempt in range(1, max_attempts + 1):
            if self._pause_due:
                self._sleep(self._settings.batch_delay_seconds)
            self._pause_due = True
            self._requests += 1
            try:
                result = self._provider.fetch_daily(batch, start, self._target)
            except PriceProviderError as error:
                if attempt == max_attempts:
                    for ticker in batch:
                        self._fail(ticker, str(error))
                else:
                    self._back_off(attempt, str(error))
            else:
                self._failed_batches_in_a_row = 0
                return result
        self._failed_batches_in_a_row += 1
        limit = self._settings.retry.max_consecutive_failed_batches
        self._aborted = self._failed_batches_in_a_row >= limit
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
        bars = self._before_recent_gap(ticker, bars)
        if self._history_changed(ticker, bars):
            self._refetch.append(ticker)
            return
        self._rows_written += self._store.upsert_bars(ticker, bars)
        self._updated += 1
        self._note_stored(ticker, bars)

    def _store_history(self, ticker: str, bars: pd.DataFrame) -> None:
        bars = self._before_recent_gap(ticker, bars)
        if bars.empty:
            # Only possible for a cached ticker: its cache is worth more than this.
            self._fail(ticker, "the new history starts after a recent missing session")
            return
        cached = self._cached.get(ticker)
        if cached and self._history_shrank(cached, bars):
            self._fail(
                ticker,
                f"provider returned a history starting {bars.index[0].date()}, "
                f"cache starts {cached.first_date}; cache kept",
            )
            return
        self._rows_written += self._store.replace_history(ticker, bars, self._history_start)
        if cached:
            self._refetched += 1
        else:
            self._updated += 1
        self._note_stored(ticker, bars)

    def _history_shrank(self, cached: TickerStatus, bars: pd.DataFrame) -> bool:
        """Return whether a new full history starts much later than it should.

        The history window moves on every day, so a cache that is older than the
        requested start is not expected back in full.
        """
        expected = max(pd.Timestamp(cached.first_date), pd.Timestamp(self._history_start))
        tolerance = pd.Timedelta(days=self._settings.history_shrink_tolerance_days)
        return bool(bars.index[0] > expected + tolerance)

    def _before_recent_gap(self, ticker: str, bars: pd.DataFrame) -> pd.DataFrame:
        """Drop the bars after a missing session that may still be published.

        That is a session among the last few, newer than the cached bars, or newer
        than the first bar if nothing is cached. Bars on other days are no gap.
        """
        cached = self._cached.get(ticker)
        known_until = pd.Timestamp(cached.last_date) if cached else bars.index[0]
        recent = self._sessions[-self._settings.gap_grace_sessions :]
        expected = recent[(recent > known_until) & (recent < bars.index[-1])]
        missing = expected.difference(bars.index)
        if missing.empty:
            return bars
        logger.info("%s: no bar for %s, later bars not stored", ticker, missing[0].date())
        return bars[bars.index < missing[0]]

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

    def _note_stored(self, ticker: str, bars: pd.DataFrame) -> None:
        """Settle a ticker; report sessions missing for good and a late history end."""
        self._settle(ticker)
        expected = self._sessions[
            (self._sessions > bars.index[0]) & (self._sessions < bars.index[-1])
        ]
        missing = [str(day.date()) for day in expected.difference(bars.index)]
        if missing:
            logger.warning(
                "%s: accepted a history without %d sessions: %s",
                ticker,
                len(missing),
                missing[0] if len(missing) == 1 else f"{missing[0]} to {missing[-1]}",
            )
        last = bars.index[-1].date()
        if last < self._target:
            self._behind[ticker] = last

    def _fail(self, ticker: str, reason: str, *, missing: bool = False) -> None:
        """Record a failure; `missing` if the provider answered without this ticker."""
        logger.error("%s: download failed, %s", ticker, reason)
        self._store.record_failure(ticker, reason, missing=missing)
        self._failed[ticker] = reason
        self._settle(ticker)

    def _settle(self, ticker: str) -> None:
        """Mark a ticker as finished for this run."""
        self._unsettled.pop(ticker, None)

    def _report_progress(self) -> None:
        if self._on_progress is not None:
            self._on_progress(self._total - len(self._unsettled), self._total)


def _years_before(day: date, years: int) -> date:
    return (pd.Timestamp(day) - pd.DateOffset(years=years)).date()
