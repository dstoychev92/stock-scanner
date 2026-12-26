"""Runs the daily pipeline in the background, one run at a time."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from enum import StrEnum
from pathlib import Path
from threading import Lock, Thread

from stock_scanner.alerts.notify import NotifierFactory
from stock_scanner.config import Settings
from stock_scanner.explain.selection import ModelFactory
from stock_scanner.explain.texts import explain_summary
from stock_scanner.pipeline import (
    PHASE_NAMES,
    CompanyProviderFactory,
    JobPhase,
    PipelineObserver,
    ProfileProviderFactory,
    run_pipeline,
)
from stock_scanner.prices.provider import PriceProvider
from stock_scanner.prices.updater import UpdateReport
from stock_scanner.scan import ScanResult
from stock_scanner.universe import UNIVERSE_DIR

logger = logging.getLogger(__name__)


class JobState(StrEnum):
    """Where a job stands."""

    IDLE = "idle"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True)
class JobStatus:
    """The current or last job. Values that do not apply to its state are None.

    Attributes:
        state: `idle` until the first job starts.
        phase: What a running job is doing.
        phase_name: The same in words.
        done: Finished stocks of a phase that goes stock by stock.
        total: All stocks of that phase; None until the first progress.
        run_id: Id of the scan that the job stored last. A running job has one as soon as
            its first scan is stored.
        scan_date: Date of that scan.
        backtest_run_id: Id of the backtest that the job stored.
        warning: Set if a successful job had to use older prices than it asked for.
        notices: What was skipped or failed in the download of company data, with the
            explanations and with the history.
        explanations: What a successful job wrote about the top stocks and what that cost, in
            plain words; None if it wrote no explanations.
        error: Why a job failed.
        started_at: Start of the job.
        finished_at: End of the job.
    """

    state: JobState = JobState.IDLE
    phase: JobPhase | None = None
    phase_name: str | None = None
    done: int | None = None
    total: int | None = None
    run_id: int | None = None
    scan_date: date | None = None
    backtest_run_id: int | None = None
    warning: str | None = None
    notices: tuple[str, ...] = ()
    explanations: str | None = None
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
        make_company_provider: CompanyProviderFactory | None = None,
        make_explanation_model: ModelFactory | None = None,
        make_profile_provider: ProfileProviderFactory | None = None,
        make_notifier: NotifierFactory | None = None,
    ) -> None:
        """Prepare the runner; nothing starts yet.

        Args:
            settings: Application settings.
            make_provider: Creates the price source, once per job that updates prices.
            directory: Folder with the member lists.
            make_company_provider: Creates the source of company data, once per job; None
                to download none.
            make_explanation_model: Creates the writer of the explanations, once per job;
                None to write none.
            make_profile_provider: Creates the source of company profiles, once per job; None
                to download none.
            make_notifier: Creates what tells the user about new alerts, once per job; None to
                tell nobody.
        """
        self._settings = settings
        self._make_company_provider = make_company_provider
        self._make_explanation_model = make_explanation_model
        self._make_profile_provider = make_profile_provider
        self._make_notifier = make_notifier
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
            phase = JobPhase.UPDATING_PRICES if update_prices else JobPhase.SCANNING
            self._status = JobStatus(
                state=JobState.RUNNING,
                phase=phase,
                phase_name=PHASE_NAMES[phase],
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
                company=self._make_company_provider,
                profiles=self._make_profile_provider,
                explain=self._make_explanation_model,
                notifier=self._make_notifier,
                directory=self._directory,
                observer=_StatusObserver(self._change),
            )
        except Exception as error:
            # Whatever went wrong, the user must see it and be able to start again.
            logger.exception("The scan job failed")
            self._change(
                state=JobState.FAILED,
                phase=None,
                phase_name=None,
                done=None,
                total=None,
                error=str(error) or type(error).__name__,
                finished_at=datetime.now(UTC),
            )
            return
        self._change(
            state=JobState.SUCCEEDED,
            phase=None,
            phase_name=None,
            done=None,
            total=None,
            run_id=result.run_id,
            scan_date=result.scan.scan_date,
            warning=_update_warning(result.update),
            notices=tuple(result.notices),
            explanations=None
            if result.explanations is None
            else explain_summary(result.explanations),
            finished_at=datetime.now(UTC),
        )

    def _change(self, **values: object) -> None:
        with self._lock:
            self._status = replace(self._status, **values)


class _StatusObserver(PipelineObserver):
    """Writes what the pipeline does into the status of the job."""

    def __init__(self, change: Callable[..., None]) -> None:
        self._change = change
        self._notices: tuple[str, ...] = ()

    def phase_started(self, phase: JobPhase) -> None:
        self._change(phase=phase, phase_name=PHASE_NAMES[phase], done=None, total=None)

    def progress(self, done: int, total: int) -> None:
        self._change(done=done, total=total)

    def scan_stored(self, run_id: int, scan: ScanResult) -> None:
        self._change(run_id=run_id, scan_date=scan.scan_date)

    def backtest_stored(self, run_id: int) -> None:
        self._change(backtest_run_id=run_id)

    def noticed(self, notice: str) -> None:
        self._notices += (notice,)
        self._change(notices=self._notices)


def _update_warning(report: UpdateReport | None) -> str | None:
    if report is None or not report.unsuccessful:
        return None
    return "The price update failed, so this scan uses the prices downloaded earlier."
