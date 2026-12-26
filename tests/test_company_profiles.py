"""Company profiles: the store, the refresh, the coverage, and the pipeline phase."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from stock_scanner.api_keys import ApiKeyError
from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.company.profiles import profile_coverage, refresh_profiles
from stock_scanner.company.provider import TemporaryCompanyDataError
from stock_scanner.company.refresh import RefreshReport
from stock_scanner.config import Settings
from stock_scanner.jobs import JobPhase
from stock_scanner.pipeline import PipelineObserver, PipelineResult, run_pipeline
from stock_scanner.storage import app_store
from stock_scanner.storage.profile_store import ProfileStore, StoredProfile
from stock_scanner.storage.sqlite import open_database
from tests.company_helpers import MAKER, NOW, SOUND, FakeCompanyProvider, FakeProfileProvider
from tests.helpers import FakeProvider, scan_bars

DAY = timedelta(days=1)
DOWN = TemporaryCompanyDataError("down")


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "app.sqlite"


@pytest.fixture
def profiles(path: Path) -> Iterator[ProfileStore]:
    store = ProfileStore(path)
    yield store
    store.close()


def refresh(
    tickers: str,
    provider: FakeProfileProvider,
    store: ProfileStore,
    settings: Settings,
    days_later: float = 0,
    **options: object,
) -> RefreshReport:
    moment = NOW + timedelta(days=days_later)
    return refresh_profiles(
        list(tickers), provider, store, settings.company, now=lambda: moment, **options
    )


def asked(provider: FakeProfileProvider) -> str:
    return "".join(ticker for ticker, _ in provider.requests)


# The store


def test_a_profile_comes_back_complete(profiles: ProfileStore) -> None:
    for ticker, profile in (("BRK.B", MAKER), ("SPY", CompanyProfile())):
        stored = StoredProfile(ticker, NOW, profile)
        profiles.add(stored)
        assert profiles.newest(ticker) == stored
    assert profiles.newest("NONE") is None


def test_the_newest_download_counts_and_none_is_changed(profiles: ProfileStore, path: Path) -> None:
    def rows() -> list[tuple]:
        with closing(sqlite3.connect(path)) as connection:
            return connection.execute("SELECT * FROM company_profiles ORDER BY id").fetchall()

    new = StoredProfile("AAA", NOW, replace(MAKER, name="New"))
    profiles.add(new)
    before = rows()
    # The order of adding does not matter, only the time of the download.
    profiles.add(StoredProfile("AAA", NOW - DAY, MAKER))
    assert rows()[:1] == before
    assert len(rows()) == 2
    assert profiles.newest("AAA") == new
    assert profiles.all_newest() == {"AAA": new}
    assert profiles.last_fetches() == {"AAA": NOW}


def test_a_database_of_version_10_keeps_its_rows(path: Path) -> None:
    with closing(open_database(path, app_store._MIGRATIONS[:10])) as old:
        old.execute("INSERT INTO company_fetch_failures VALUES (1, 'AAA', '2024-06-14', 'down')")
        old.commit()
    with closing(ProfileStore(path)) as store:
        assert store.all_newest() == store.failures() == {}
        store.add(StoredProfile("AAA", NOW, MAKER))
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 16
        assert connection.execute("SELECT ticker FROM company_fetch_failures").fetchall() == [
            ("AAA",)
        ]


# The refresh


def test_missing_and_old_profiles_are_downloaded(
    profiles: ProfileStore, settings: Settings
) -> None:
    provider = FakeProfileProvider()
    refresh("A", provider, profiles, settings, days_later=-7)
    refresh("B", provider, profiles, settings, days_later=-6.9)
    provider.requests.clear()
    progress = []
    report = refresh(
        "ABCA", provider, profiles, settings, on_progress=lambda *step: progress.append(step)
    )
    assert asked(provider) == "CA"
    assert (report.requested, report.up_to_date, report.fetched) == (3, 1, 2)
    assert progress == [(2, 3), (3, 3)]
    stored = profiles.newest("A")
    assert stored == StoredProfile("A", NOW, MAKER)


def test_an_interrupted_refresh_goes_on_where_it_stopped(
    profiles: ProfileStore, settings: Settings
) -> None:
    provider = FakeProfileProvider(failures={"C": [KeyboardInterrupt()]})
    with pytest.raises(KeyboardInterrupt):
        refresh("ABCD", provider, profiles, settings)
    provider.requests.clear()
    assert refresh("ABCD", provider, profiles, settings).up_to_date == 2
    assert asked(provider) == "CD"


def test_failures_are_recorded_and_end_the_run_in_a_row(
    profiles: ProfileStore, settings: Settings
) -> None:
    provider = FakeProfileProvider(failures={ticker: [DOWN] for ticker in "ACDEFG"})
    report = refresh("ABCDEFGH", provider, profiles, settings)
    assert report.abort_reason == "5 failures in a row, the last one: down"
    assert (report.fetched, report.not_attempted) == (1, ["H"])
    assert set(profiles.failures()) == set("ACDEFG")
    # A success ends the failure of a ticker.
    refresh("A", FakeProfileProvider(), profiles, settings, days_later=1)
    assert "A" not in profiles.failures()


def test_unknown_tickers_do_not_end_the_run(profiles: ProfileStore, settings: Settings) -> None:
    provider = FakeProfileProvider({"H": MAKER}, strict=True)
    report = refresh("ABCDEFGH", provider, profiles, settings)
    assert (len(report.failed), report.fetched, report.abort_reason) == (7, 1, None)


def test_retries(profiles: ProfileStore, settings: Settings) -> None:
    provider = FakeProfileProvider(strict=True)
    refresh("A", provider, profiles, settings, retry=False)
    for day in range(1, 4):
        refresh("A", provider, profiles, settings, days_later=day)
    # Not for a user who waits, and not after three failures.
    assert [retry for _, retry in provider.requests] == [False, True, True, False]


def test_coverage(profiles: ProfileStore, settings: Settings) -> None:
    refresh("O", FakeProfileProvider(), profiles, settings, days_later=-8)
    fund = FakeProfileProvider({"F": CompanyProfile(name="Fund"), "X": MAKER}, strict=True)
    refresh("FGX", fund, profiles, settings)
    coverage = profile_coverage(profiles, list("OFGN"), settings, NOW)
    assert (coverage.members, coverage.with_profile, coverage.with_description) == (4, 2, 1)
    assert coverage.due == 3
    assert (coverage.oldest, coverage.newest) == (NOW - 8 * DAY, NOW)
    assert [failure.ticker for failure in coverage.failures] == ["G"]


# The pipeline


class Phases(PipelineObserver):
    """Notes the phases and what is stored before each."""

    def __init__(self) -> None:
        self.phases: list[JobPhase] = []

    def phase_started(self, phase: JobPhase) -> None:
        self.phases.append(phase)


def run(
    settings: Settings, folder: Path, provider: FakeProfileProvider, moment: datetime = NOW
) -> tuple[PipelineResult, list[JobPhase]]:
    def no_key(_: Settings) -> FakeCompanyProvider:
        raise ApiKeyError("KEY is not set")

    observer = Phases()
    result = run_pipeline(
        settings,
        FakeProvider(scan_bars()),
        directory=folder,
        company=no_key,
        profiles=lambda _: provider,
        observer=observer,
        now=lambda: moment,
    )
    return result, observer.phases


def test_the_pipeline_downloads_profiles_last_and_without_a_key(
    small: Settings, tmp_path: Path
) -> None:
    provider = FakeProfileProvider()
    result, phases = run(small, tmp_path, provider)
    assert asked(provider) == "AAABBBCCCDDD"
    assert phases[-2:] == [JobPhase.RECORDING_HISTORY, JobPhase.REFRESHING_PROFILES]
    [notice] = result.notices  # about the key
    assert "KEY is not set" in notice
    with closing(ProfileStore(small.storage.app_db)) as store:
        assert store.newest("DDD") is not None
    # Nothing is due the next time.
    _, phases = run(small, tmp_path, provider, NOW + DAY)
    assert JobPhase.REFRESHING_PROFILES not in phases
    assert len(provider.requests) == 4


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (DOWN, "No company profiles could be downloaded for any of the 4 stocks."),
        (RuntimeError("odd"), "The download of company profiles failed. Reason: odd."),
    ],
)
def test_a_problem_with_profiles_is_a_notice(
    small: Settings, tmp_path: Path, error: Exception, expected: str
) -> None:
    failures = {ticker: [error] for ticker in ("AAA", "BBB", "CCC", "DDD")}
    result, _ = run(small, tmp_path, FakeProfileProvider(failures=failures))
    assert result.notices[-1] == expected
    assert (result.run_id, result.logged is not None) == (1, True)


def test_figures_and_profiles_in_one_run(small: Settings, tmp_path: Path) -> None:
    provider = FakeProfileProvider()
    observer = Phases()
    run_pipeline(
        small,
        FakeProvider(scan_bars()),
        directory=tmp_path,
        company=lambda _: FakeCompanyProvider({"AAA": SOUND}),
        profiles=lambda _: provider,
        observer=observer,
    )
    again = observer.phases.index(JobPhase.RATING_AGAIN)
    assert observer.phases.index(JobPhase.REFRESHING_FIGURES) < again
    assert observer.phases[-1] == JobPhase.REFRESHING_PROFILES
