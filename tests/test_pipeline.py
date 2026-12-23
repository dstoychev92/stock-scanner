"""The daily pipeline and its background job, with a fake price provider."""

from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date
from pathlib import Path
from threading import Event

import pytest

from stock_scanner.analysis import ScanError
from stock_scanner.config import REPO_ROOT, Settings, load_settings
from stock_scanner.jobs import JobPhase, JobRunningError, JobState, PipelineJob
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.pipeline import backtest_cached_prices, preset_tickers, run_pipeline
from stock_scanner.prices.provider import PriceBatch, PriceProvider, PriceProviderError
from stock_scanner.prices.updater import UpdateReport
from stock_scanner.signals.engine import UniverseSignals, compute_universe_signals
from stock_scanner.storage.app_store import AppStore
from tests.helpers import FakeProvider, scan_bars, tune, with_small_universe

FRIDAY = date(2024, 6, 14)
TICKERS = ["SPY", "^VIX", "AAA", "BBB", "CCC", "DDD"]
WAIT = 60


@pytest.fixture
def small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setattr(MarketCalendar, "latest_closed_session", lambda self: FRIDAY)
    settings = load_settings(
        REPO_ROOT / "config/defaults.toml", tmp_path / "none.toml", root=tmp_path
    )
    settings = tune(settings, "prices", batch_size=4, batch_delay_seconds=0)
    settings = tune(settings, "prices.retry", max_attempts=1)
    return with_small_universe(settings, tmp_path)


class PausedProvider(FakeProvider):
    """Holds back its second answer until the test lets it go on."""

    def __post_init__(self) -> None:
        super().__post_init__()
        self.asked, self.go_on = Event(), Event()

    def fetch_daily(self, tickers: list[str], start: date, end: date) -> PriceBatch:
        if self.requests:
            self.asked.set()
            assert self.go_on.wait(WAIT)
        return super().fetch_daily(tickers, start, end)


@pytest.fixture
def paused() -> Iterator[PausedProvider]:
    provider = PausedProvider(scan_bars())
    yield provider
    provider.go_on.set()


def make_job(settings: Settings, provider: PriceProvider, directory: Path) -> PipelineJob:
    return PipelineJob(settings, lambda _: provider, directory)


def test_pipeline_updates_scans_and_saves(small: Settings, tmp_path: Path) -> None:
    events: list[object] = []
    result = run_pipeline(
        small,
        FakeProvider(scan_bars()),
        directory=tmp_path,
        on_progress=lambda done, total: events.append((done, total)),
        on_updated=events.append,
    )
    assert result.update is not None
    assert not result.update.unsuccessful
    assert events == [(4, 6), (6, 6), result.update]
    with closing(AppStore(small.storage.app_db)) as store:
        assert store.latest_scan() == result.scan
        assert [run.id for run in store.scan_runs()] == [result.run_id]
        assert store.latest_backtest() == result.backtest
    assert result.backtest_run_id == 1
    assert result.backtest.as_of == result.scan.scan_date


def test_backtest_without_a_scan(small: Settings, tmp_path: Path) -> None:
    with pytest.raises(ScanError):
        backtest_cached_prices(small, directory=tmp_path)
    pipeline = run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    run_id, backtest = backtest_cached_prices(small, directory=tmp_path)
    assert run_id == 2
    assert backtest.statistics == pipeline.backtest.statistics
    with closing(AppStore(small.storage.app_db)) as store:
        assert store.latest_backtest() == backtest
        assert len(store.scan_runs()) == 1


def test_the_universe_is_analysed_once(
    small: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def count(*arguments: object, **options: object) -> UniverseSignals:
        calls.append(arguments)
        return compute_universe_signals(*arguments, **options)

    monkeypatch.setattr("stock_scanner.analysis.compute_universe_signals", count)
    run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    assert len(calls) == 1


def test_pipeline_without_an_update(small: Settings, tmp_path: Path) -> None:
    with pytest.raises(ScanError):
        run_pipeline(small, None, directory=tmp_path)
    run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    updates: list[UpdateReport] = []
    result = run_pipeline(small, None, directory=tmp_path, on_updated=updates.append)
    assert (result.run_id, result.update, updates) == (2, None, [])


def test_preset_tickers(small: Settings, tmp_path: Path) -> None:
    assert preset_tickers(small, directory=tmp_path) == TICKERS
    assert preset_tickers(small, "small", 1, tmp_path) == TICKERS[:3]


def test_job_lifecycle(small: Settings, tmp_path: Path, paused: PausedProvider) -> None:
    job = make_job(small, paused, tmp_path)
    assert job.status().state == JobState.IDLE
    started = job.start(update_prices=True)
    assert (started.state, started.phase) == (JobState.RUNNING, JobPhase.UPDATING_PRICES)
    assert (started.done, started.total) == (None, None)

    assert paused.asked.wait(WAIT)
    running = job.status()
    assert running.phase == JobPhase.UPDATING_PRICES
    assert (running.done, running.total) == (4, 6)
    with pytest.raises(JobRunningError):
        job.start(update_prices=True)

    paused.go_on.set()
    finished = job.wait(WAIT)
    assert finished.state == JobState.SUCCEEDED
    assert (finished.run_id, finished.scan_date) == (1, FRIDAY)
    assert finished.phase is finished.done is finished.total is None
    assert finished.error is finished.warning is None
    assert finished.started_at is not None
    assert finished.finished_at is not None
    assert finished.finished_at.tzinfo == UTC
    assert finished.started_at < finished.finished_at


def test_job_shows_the_scanning_phase(
    small: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = []

    def scan(*_: object) -> None:
        seen.append(job.status())
        raise ScanError("stop here")

    monkeypatch.setattr("stock_scanner.pipeline.run_scan", scan)
    job = make_job(small, FakeProvider(scan_bars()), tmp_path)
    for update_prices in (True, False):
        job.start(update_prices=update_prices)
        job.wait(WAIT)
    assert [(status.phase, status.done, status.total) for status in seen] == [
        (JobPhase.SCANNING, None, None)
    ] * 2


def test_a_failed_job_keeps_its_error_until_the_next_one(small: Settings, tmp_path: Path) -> None:
    job = make_job(small, FakeProvider(scan_bars()), tmp_path)
    job.start(update_prices=False)
    failed = job.wait(WAIT)
    assert failed.state == JobState.FAILED
    assert failed.error == "the benchmark is not in the price cache"
    assert failed.run_id is failed.phase is None
    assert job.status() == failed

    job.start(update_prices=True)
    succeeded = job.wait(WAIT)
    assert (succeeded.state, succeeded.error) == (JobState.SUCCEEDED, None)


def test_a_provider_that_cannot_be_created_fails_the_job(small: Settings, tmp_path: Path) -> None:
    def broken(_: Settings) -> PriceProvider:
        raise RuntimeError

    job = PipelineJob(small, broken, tmp_path)
    job.start(update_prices=True)
    assert job.wait(WAIT).error == "RuntimeError"


def test_job_warns_when_the_update_failed(
    small: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    # A new session to ask for, but the provider is down.
    monkeypatch.setattr(MarketCalendar, "latest_closed_session", lambda self: date(2024, 6, 17))
    down = FakeProvider({}, failures=[PriceProviderError("down")] * 9)
    job = make_job(small, down, tmp_path)
    job.start(update_prices=True)
    status = job.wait(WAIT)
    assert (status.state, status.scan_date) == (JobState.SUCCEEDED, FRIDAY)
    assert status.warning is not None
    assert "price update failed" in status.warning
