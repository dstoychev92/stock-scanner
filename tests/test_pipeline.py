"""The daily pipeline and its background job, with a fake price provider."""

from collections.abc import Iterator, Mapping
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Event

import pytest

from stock_scanner.analysis import ScanError
from stock_scanner.api_keys import ApiKeyError
from stock_scanner.company.provider import CompanyDataError, KeyRefusedError
from stock_scanner.config import Settings
from stock_scanner.jobs import JobPhase, JobRunningError, JobState, PipelineJob
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.pipeline import (
    PHASE_NAMES,
    PipelineObserver,
    PipelineResult,
    backtest_cached_prices,
    preset_tickers,
    run_pipeline,
)
from stock_scanner.plans.backtest import PlanBacktest
from stock_scanner.prices.provider import PriceBatch, PriceProvider, PriceProviderError
from stock_scanner.prices.updater import UpdateReport
from stock_scanner.scan import ScanResult
from stock_scanner.signals.engine import UniverseSignals, compute_universe_signals
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.plan_store import PlanStore
from stock_scanner.strategies import Strategy
from tests.company_helpers import SOUND, FakeCompanyProvider, earnings_on, news_item, with_metrics
from tests.helpers import FRIDAY, FakeProvider, scan_bars

TICKERS = ["SPY", "^VIX", "AAA", "BBB", "CCC", "DDD"]
WAIT = 60


class Recorder(PipelineObserver):
    """Notes everything that a run reports, in order."""

    def __init__(self) -> None:
        self.events: list[object] = []
        self.scans: list[ScanResult] = []

    def phase_started(self, phase: JobPhase) -> None:
        self.events.append(phase)

    def progress(self, done: int, total: int) -> None:
        self.events.append((done, total))

    def prices_updated(self, report: UpdateReport) -> None:
        self.events.append(report)

    def scan_stored(self, run_id: int, scan: ScanResult) -> None:
        self.events.append(f"scan {run_id}")
        self.scans.append(scan)

    def backtest_stored(self, run_id: int) -> None:
        self.events.append(f"backtest {run_id}")

    def plans_tested(self, tests: Mapping[Strategy, PlanBacktest]) -> None:
        self.events.append(f"plans {' '.join(tests)}")

    def noticed(self, notice: str) -> None:
        self.events.append(notice)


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
    recorder = Recorder()
    result = run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path, observer=recorder)
    assert result.update is not None
    assert not result.update.unsuccessful
    assert recorder.events == [
        JobPhase.UPDATING_PRICES,
        (4, 6),
        (6, 6),
        result.update,
        JobPhase.SCANNING,
        "scan 1",
        JobPhase.BACKTESTING,
        "backtest 1",
        JobPhase.TESTING_PLANS,
        "plans short_term medium_term long_term",
        JobPhase.RECORDING_HISTORY,
    ]
    assert result.notices == []
    with closing(AppStore(small.storage.app_db)) as store:
        assert store.latest_scan() == result.scan
        assert [run.id for run in store.scan_runs()] == [result.run_id]
        assert store.latest_backtest() == result.backtest
    assert result.backtest_run_id == 1
    assert result.backtest.as_of == result.scan.scan_date
    with closing(PlanStore(small.storage.app_db)) as plans:
        assert plans.tests_of(1) == result.plan_tests
        assert plans.tests_of(2) == {}


def test_a_failed_test_of_the_plans_does_not_stop_a_run(
    small: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("no luck")

    monkeypatch.setattr("stock_scanner.pipeline.run_plan_tests", fail)
    result = run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    assert result.plan_tests is None
    [notice] = result.notices
    assert notice.startswith("The plans were not tested on the past prices: ")
    with closing(PlanStore(small.storage.app_db)) as plans:
        assert plans.tests_of(result.backtest_run_id) == {}


def test_backtest_without_a_scan(small: Settings, tmp_path: Path) -> None:
    with pytest.raises(ScanError):
        backtest_cached_prices(small, directory=tmp_path)
    pipeline = run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    run_id, backtest, plan_tests = backtest_cached_prices(small, directory=tmp_path)
    assert run_id == 2
    assert backtest.statistics == pipeline.backtest.statistics
    assert plan_tests == pipeline.plan_tests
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
    recorder = Recorder()
    result = run_pipeline(small, None, directory=tmp_path, observer=recorder)
    assert (result.run_id, result.update) == (2, None)
    assert recorder.events[0] == JobPhase.SCANNING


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


# Company data


SATURDAY = datetime(2024, 6, 15, 12, tzinfo=UTC)
FIGURES = {
    "AAA": SOUND,
    "BBB": with_metrics(revenueGrowthTTMYoy=2.0),
    "CCC": with_metrics(peTTM=None, epsTTM=-1.0),
}
DOWN = CompanyDataError("down")
COMPANY_PHASES = {JobPhase.ENRICHING, JobPhase.REFRESHING_FIGURES, JobPhase.RATING_AGAIN}


def run_with(
    company: FakeCompanyProvider, settings: Settings, folder: Path
) -> tuple[PipelineResult, Recorder]:
    recorder = Recorder()
    result = run_pipeline(
        settings,
        FakeProvider(scan_bars()),
        company=lambda _: company,
        directory=folder,
        observer=recorder,
        now=lambda: SATURDAY,
    )
    return result, recorder


def stored_scans(settings: Settings) -> int:
    with closing(AppStore(settings.storage.app_db)) as store:
        return len(store.scan_runs())


def test_company_phases_in_order(
    small: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    analyses = []

    def count(*arguments: object, **options: object) -> UniverseSignals:
        analyses.append(arguments)
        return compute_universe_signals(*arguments, **options)

    monkeypatch.setattr("stock_scanner.analysis.compute_universe_signals", count)
    company = FakeCompanyProvider(
        fundamentals=FIGURES,
        calendar=[earnings_on("AAA", date(2024, 6, 20)), earnings_on("BBB", date(2024, 6, 27))],
        news={"AAA": [news_item(1)]},
    )
    result, recorder = run_with(company, small, tmp_path)
    events = [event for event in recorder.events if not isinstance(event, UpdateReport)]
    assert events == [
        JobPhase.UPDATING_PRICES,
        (4, 6),
        (6, 6),
        JobPhase.SCANNING,
        JobPhase.ENRICHING,
        (1, 3),
        (2, 3),
        (3, 3),
        "scan 1",
        JobPhase.BACKTESTING,
        "backtest 1",
        JobPhase.TESTING_PLANS,
        "plans short_term medium_term long_term",
        JobPhase.REFRESHING_FIGURES,
        (1, 4),
        (2, 4),
        (3, 4),
        (4, 4),
        JobPhase.RATING_AGAIN,
        "scan 2",
        JobPhase.RECORDING_HISTORY,
    ]
    assert (result.run_id, result.notices, len(analyses)) == (2, [], 1)

    first, second = recorder.scans
    assert second == result.scan
    with closing(AppStore(small.storage.app_db)) as store:
        assert store.latest_scan() == second
    assert (first.signs_only, second.signs_only) == (True, False)
    assert second.signs_only_count == 0
    for scan in (first, second):
        earnings = {row.ticker: row.earnings for row in scan.rows}
        assert (earnings["AAA"].sessions, earnings["AAA"].soon) == (3, True)  # over Juneteenth
        assert (earnings["BBB"].sessions, earnings["BBB"].soon) == (8, False)
        assert earnings["CCC"].date is None
    signs = [
        {row.ticker: row.ratings["long_term"].signs for row in scan.rows}
        for scan in (first, second)
    ]
    assert signs[0] == signs[1]


def test_fresh_figures_are_used_at_once_and_not_downloaded_again(
    small: Settings, tmp_path: Path
) -> None:
    before, _ = run_with(FakeCompanyProvider(fundamentals=FIGURES), small, tmp_path)
    # DDD never has figures, so one stock stays due; it brings no snapshot.
    company = FakeCompanyProvider(fundamentals=FIGURES)
    result, recorder = run_with(company, small, tmp_path)
    assert [name for kind, name, *_ in company.requests if kind == "figures"] == ["DDD"]
    assert result.run_id == 3
    assert JobPhase.RATING_AGAIN not in recorder.events
    assert result.scan.rows == before.scan.rows


def test_without_a_key_the_run_completes(small: Settings, tmp_path: Path) -> None:
    def no_key(_: Settings) -> FakeCompanyProvider:
        raise ApiKeyError("NAME is not set")

    recorder = Recorder()
    result = run_pipeline(
        small, FakeProvider(scan_bars()), company=no_key, directory=tmp_path, observer=recorder
    )
    [notice] = result.notices
    assert notice.endswith("were not downloaded. NAME is not set.")
    assert notice in recorder.events
    assert not COMPANY_PHASES & {event for event in recorder.events if type(event) is JobPhase}
    assert result.scan.signs_only
    assert result.backtest_run_id == 1


def test_a_refused_key_stops_the_company_phases(small: Settings, tmp_path: Path) -> None:
    company = FakeCompanyProvider(FIGURES, failures={"": [KeyRefusedError("bad key")]})
    result, recorder = run_with(company, small, tmp_path)
    assert len(company.requests) == 1
    assert "Reason: bad key." in result.notices[0]
    assert JobPhase.REFRESHING_FIGURES not in recorder.events
    assert (result.run_id, stored_scans(small)) == (1, 1)


def test_a_key_that_is_refused_during_the_refresh(small: Settings, tmp_path: Path) -> None:
    company = FakeCompanyProvider(FIGURES)
    original = company.fetch_fundamentals

    def refuse_the_second(ticker: str, *, retry: bool = True) -> object:
        if ticker == "BBB":
            raise KeyRefusedError("bad key")
        return original(ticker, retry=retry)

    company.fetch_fundamentals = refuse_the_second
    result, _ = run_with(company, small, tmp_path)
    [notice] = result.notices
    assert "stopped early, after 1 stocks. Reason: bad key." in notice
    # What did arrive is used.
    assert (result.run_id, result.scan.signs_only_count) == (2, 2)


def test_failures_become_notices(small: Settings, tmp_path: Path) -> None:
    company = FakeCompanyProvider(failures={"": [DOWN], "AAA": [DOWN]})
    result, recorder = run_with(company, small, tmp_path)
    enriched, refreshed = result.notices
    assert "earnings calendar could not be downloaded" in enriched
    assert "for 1 of the 3 top stocks" in enriched
    assert refreshed == "No company figures could be downloaded for any of the 4 stocks."
    assert JobPhase.RATING_AGAIN not in recorder.events
    assert (result.run_id, stored_scans(small)) == (1, 1)


def test_job_status_through_the_company_phases(small: Settings, tmp_path: Path) -> None:
    seen = []

    class Watching(FakeCompanyProvider):
        def fetch_earnings_dates(self, *arguments: object, **options: object) -> list:
            seen.append(job.status())
            return super().fetch_earnings_dates(*arguments, **options)

        def fetch_fundamentals(self, ticker: str, *, retry: bool = True) -> object:
            seen.append(job.status())
            return super().fetch_fundamentals(ticker, retry=retry)

    company = Watching(FIGURES, failures={"": [DOWN]})
    job = PipelineJob(small, lambda _: FakeProvider(scan_bars()), tmp_path, lambda _: company)
    job.start(update_prices=True)
    finished = job.wait(WAIT)
    calendar, *_, last = seen
    assert (calendar.phase, calendar.run_id, calendar.notices) == (JobPhase.ENRICHING, None, ())
    assert calendar.phase_name == PHASE_NAMES[JobPhase.ENRICHING]
    # The first scan is there to be seen while the figures are downloaded.
    assert (last.phase, last.done, last.total) == (JobPhase.REFRESHING_FIGURES, 3, 4)
    assert (last.run_id, last.scan_date, last.backtest_run_id) == (1, FRIDAY, 1)
    assert len(last.notices) == 1
    assert (finished.state, finished.run_id) == (JobState.SUCCEEDED, 2)
    assert finished.phase is finished.phase_name is finished.done is None
    assert finished.notices == last.notices


def test_every_phase_has_a_name() -> None:
    assert list(PHASE_NAMES) == list(JobPhase)


def test_figures_are_stored_for_the_whole_preset(small: Settings, tmp_path: Path) -> None:
    run_with(FakeCompanyProvider({**FIGURES, "DDD": SOUND}), small, tmp_path)
    with closing(CompanyStore(small.storage.app_db)) as store:
        assert list(store.newest_snapshots()) == ["AAA", "BBB", "CCC", "DDD"]
