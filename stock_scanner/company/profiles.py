"""Keeps the stored company profiles up to date, and tells how complete they are."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from stock_scanner.company.profile_provider import CompanyProfileProvider
from stock_scanner.company.refresh import (
    Clock,
    ProgressCallback,
    RefreshReport,
    is_due,
    refresh_stale,
    utc_now,
)
from stock_scanner.config import CompanySettings, Settings
from stock_scanner.storage.download_log import FetchFailure
from stock_scanner.storage.profile_store import ProfileStore, StoredProfile


@dataclass(frozen=True)
class ProfileCoverage:
    """How complete the stored profiles of some stocks are.

    Attributes:
        members: Number of the stocks.
        with_profile: Those with a profile, however old.
        with_description: Those whose newest profile has a description.
        due: Those that the next update would download, the ones without a profile included.
        oldest: When the oldest of the newest profiles was downloaded; None without any.
        newest: The same for the newest one.
        failures: Stocks whose last download failed, by ticker.
    """

    members: int
    with_profile: int
    with_description: int
    due: int
    oldest: datetime | None
    newest: datetime | None
    failures: list[FetchFailure]


def refresh_profiles(
    tickers: Sequence[str],
    provider: CompanyProfileProvider,
    store: ProfileStore,
    settings: CompanySettings,
    *,
    now: Clock = utc_now,
    on_progress: ProgressCallback | None = None,
    retry: bool = True,
) -> RefreshReport:
    """Download the profiles of all tickers whose stored ones are missing or old.

    By the same rules as `refresh_figures`, also when it is interrupted.

    Args:
        tickers: Canonical tickers; duplicates are ignored.
        provider: Source of the profiles.
        store: Where they are kept.
        settings: When profiles are old, and when to give up.
        now: Returns the current time.
        on_progress: Called after every ticker with the finished and total tickers.
        retry: Whether to try again after a temporary failure. Off for a user who waits.
    """
    may_retry = retry

    def download(ticker: str, *, retry: bool) -> None:
        profile = provider.fetch_profile(ticker, retry=retry and may_retry)
        store.add(StoredProfile(ticker, now(), profile))

    return refresh_stale(
        "company profiles",
        tickers,
        store,
        download,
        settings,
        refresh_after_days=settings.profile.max_age_days,
        now=now,
        on_progress=on_progress,
    )


def profile_coverage(
    store: ProfileStore, members: Sequence[str], settings: Settings, moment: datetime
) -> ProfileCoverage:
    """Summarise what is stored about the profiles of some stocks."""
    wanted = set(members)
    stored = {ticker: entry for ticker, entry in store.all_newest().items() if ticker in wanted}
    fetched = {ticker: entry.fetched_at for ticker, entry in stored.items()}
    max_age = settings.company.profile.max_age_days
    failures = [entry for entry in store.failures().values() if entry.ticker in wanted]
    return ProfileCoverage(
        members=len(wanted),
        with_profile=len(stored),
        with_description=sum(entry.profile.description is not None for entry in stored.values()),
        due=sum(is_due(fetched.get(ticker), max_age, moment) for ticker in wanted),
        oldest=min(fetched.values(), default=None),
        newest=max(fetched.values(), default=None),
        failures=sorted(failures, key=lambda failure: failure.ticker),
    )
