"""Runs the daily pipeline in the background, one run at a time."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from enum import StrEnum
from pathlib import Path
from threading import Lock, Thread

from stock_scanner.config import Settings
from stock_scanner.pipeline import run_pipeline
from stock_scanner.prices.provider import PriceProvider
from stock_scanner.prices.updater import UpdateReport
from stock_scanner.universe import UNIVERSE_DIR

logger = logging.getLogger(__name__)


class JobState(StrEnum):
    """Where a job stands."""

    IDLE = "idle"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class JobPhase(StrEnum):
    """What a running job is doing."""

    UPDATING_PRICES = "updating_prices"
    SCANNING = "scanning"


@dataclass(frozen=True)
class JobStatus:
    """The current or last job. Values that do not apply to its state are None.

    Attributes:
        state: `idle` until the first job starts.
        phase: What a running job is doing.
        done: Finished tickers while prices are updated.
        total: All tickers while prices are updated; None until the first progress.
        run_id: Id of the scan that a successful job stored.
        scan_date: Date of that scan.
        warning: Set if a successful job had to use older prices than it asked for.
        error: Why a job failed.
        started_at: Start of the job.
        finished_at: End of the job.
    """

    state: JobState = JobState.IDLE
    phase: JobPhase | None = None
    done: int | None = None
    total: int | None = None
    run_id: int | None = None
    scan_date: date | None = None
    warning: str | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class JobRunningError(Exception):
    """A job was started while another one is running."""


class PipelineJob:
    """Runs the pipeline in a worker thread. All methods can be called from any thread."""

    def __init__(
        self,
        settings: Settings,
        make_provider: Callable[[Settings], PriceProvider],
        directory: Path = UNIVERSE_DIR,
    ) -> None:
        """Prepare the runner; nothing starts yet.

        Args:
            settings: Application settings.
            make_provider: Creates the price source, once per job that updates prices.
            directory: Folder with the member lists.
        """
        self._settings = settings
        self._make_provider = make_provider
        self._directory = directory
        self._lock = Lock()
        self._status = JobStatus()
        self._thread: Thread | None = None

    def status(self) -> JobStatus:
        """Return the status of the running job, else of the last one."""
        with self._lock:
            return self._status

    def start(self, *, update_prices: bool) -> JobStatus:
        """Start a job and return its first status.

        Raises:
            JobRunningError: If a job is running.
        """
        with self._lock:
            if self._status.state == JobState.RUNNING:
                raise JobRunningError("A scan is already running.")
            self._status = JobStatus(
                state=JobState.RUNNING,
                phase=JobPhase.UPDATING_PRICES if update_prices else JobPhase.SCANNING,
                started_at=datetime.now(UTC),
            )
            # A daemon, so that closing the app does not wait for a download. Every write
            # to the databases is a transaction, so stopping halfway leaves them intact.
            self._thread = Thread(
                target=self._run, args=(update_prices,), name="pipeline", daemon=True
            )
            self._thread.start()
            return self._status

    def wait(self, timeout: float | None = None) -> JobStatus:
        """Wait until the running job, if any, has ended, and return the status."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
        return self.status()

    def _run(self, update_prices: bool) -> None:
        try:
            result = run_pipeline(
                self._settings,
                self._make_provider(self._settings) if update_prices else None,
                directory=self._directory,
                on_progress=lambda done, total: self._change(done=done, total=total),
                on_updated=lambda _: self._change(phase=JobPhase.SCANNING, done=None, total=None),
            )
        except Exception as error:
            # Whatever went wrong, the user must see it and be able to start again.
            logger.exception("The scan job failed")
            self._change(
                state=JobState.FAILED,
                phase=None,
                done=None,
                total=None,
                error=str(error) or type(error).__name__,
                finished_at=datetime.now(UTC),
            )
            return
        self._change(
            state=JobState.SUCCEEDED,
            phase=None,
            run_id=result.run_id,
            scan_date=result.scan.scan_date,
            warning=_update_warning(result.update),
            finished_at=datetime.now(UTC),
        )

    def _change(self, **values: object) -> None:
        with self._lock:
            self._status = replace(self._status, **values)


def _update_warning(report: UpdateReport | None) -> str | None:
    if report is None or not report.unsuccessful:
        return None
    return "The price update failed, so this scan uses the prices downloaded earlier."
