"""A check on demand while the pipeline runs: refused until its results are stored, then not."""

import threading
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, field

import pytest

from stock_scanner.check.result import CheckOrigin, CheckState
from stock_scanner.check.run import ScanRunningError
from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.explain.selection import make_explanation_model
from stock_scanner.jobs import JobPhase, JobRunningError, JobState, PipelineJob
from stock_scanner.pipeline import PipelineObserver, run_pipeline
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.profile_store import ProfileStore
from tests.check_helpers import FRIDAY_EVENING, STORY, CheckWorld
from tests.company_helpers import MAKER, FakeCompanyProvider

WAIT = 60


@dataclass
class SlowProfiles:
    """Lets the first download of a profile wait until the test goes on."""

    started: threading.Event = field(default_factory=threading.Event)
    go_on: threading.Event = field(default_factory=threading.Event)

    def fetch_profile(self, ticker: str, *, retry: bool = True) -> CompanyProfile:
        self.started.set()
        assert self.go_on.wait(WAIT)
        return MAKER


@pytest.fixture
def slow() -> Iterator[SlowProfiles]:
    profiles = SlowProfiles()
    yield profiles
    profiles.go_on.set()


class CheckInEveryPhase(PipelineObserver):
    """Tries a check at the start of every phase and notes in which ones it was refused."""

    def __init__(self, world: CheckWorld) -> None:
        self._world = world
        self.refused: dict[JobPhase, bool] = {}

    def phase_started(self, phase: JobPhase) -> None:
        try:
            self._world.check(refresh=True)
        except ScanRunningError:
            self.refused[phase] = True
        else:
            self.refused[phase] = False


def test_a_check_is_refused_in_every_phase_but_the_last(world: CheckWorld) -> None:
    observer = CheckInEveryPhase(world)
    assert world.company is not None
    company = FakeCompanyProvider(world.company.fundamentals)
    result = run_pipeline(
        world.settings,
        world.prices,
        company=lambda _: company,
        profiles=lambda _: world.profiles,
        explain=make_explanation_model,
        directory=world.folder,
        observer=observer,
        now=lambda: FRIDAY_EVENING,
    )
    assert result.notices == []
    allowed = [phase for phase, refused in observer.refused.items() if not refused]
    assert allowed == [JobPhase.REFRESHING_PROFILES]
    assert {JobPhase.UPDATING_PRICES, JobPhase.EXPLAINING, JobPhase.RECORDING_HISTORY} <= set(
        observer.refused
    )


def test_a_check_beside_the_download_of_profiles(world: CheckWorld, slow: SlowProfiles) -> None:
    job = PipelineJob(
        world.settings, lambda _: world.prices, world.folder, make_profile_provider=lambda _: slow
    )
    job.start(update_prices=False)
    assert slow.started.wait(WAIT)
    status = job.status()
    assert (status.state, status.phase) == (JobState.RUNNING, JobPhase.REFRESHING_PROFILES)
    # The app starts no second run until this one has ended.
    with pytest.raises(JobRunningError):
        job.start(update_prices=False)

    # It downloads and stores news, figures and its own profile, and is logged.
    world.with_news(EXTRA=[STORY])
    result = world.check("EXTRA")
    assert (result.origin, result.state) == (CheckOrigin.NEW, CheckState.WRITTEN)
    assert result.check.name == MAKER.name
    assert job.status().phase == JobPhase.REFRESHING_PROFILES

    slow.go_on.set()
    ended = job.wait(WAIT)
    assert (ended.state, ended.notices) == (JobState.SUCCEEDED, ())
    with closing(ProfileStore(world.settings.storage.app_db)) as store:
        assert set(store.all_newest()) == {"AAA", "BBB", "CCC", "DDD", "EXTRA"}
        assert store.failures() == {}
    with closing(HistoryStore(world.settings.storage.app_db)) as store:
        assert len(store.entries("EXTRA")) == 1
