"""Fakes and builders for the tests of the company data."""

from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta

from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.company.provider import (
    CompanyNews,
    EarningsDate,
    EarningsSurprise,
    Fundamentals,
    NewsGap,
    NewsItem,
    NoCompanyDataError,
    SeriesPoint,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
TODAY = NOW.date()


class FakeClock:
    """A clock that only moves when somebody sleeps."""

    def __init__(self) -> None:
        self.start = 1_798_000_000.0
        self.now = self.start
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def yearly(*values: float | None) -> list[SeriesPoint]:
    """Return a series of fiscal years, the newest value first."""
    return [SeriesPoint(date(2025 - age, 12, 31), value) for age, value in enumerate(values)]


def quarterly(*values: float | None) -> list[SeriesPoint]:
    """Return a series of quarters, the newest value first."""
    newest = date(2026, 9, 30)
    return [SeriesPoint(newest - timedelta(days=91 * i), v) for i, v in enumerate(values)]


def surprise(percent: float | None) -> EarningsSurprise:
    return EarningsSurprise(date(2026, 9, 30), 1.0, 1.0, percent)


# A company for which every figure can be computed.
SOUND = Fundamentals(
    metrics={
        "revenueGrowthTTMYoy": 12.5,
        "epsGrowthTTMYoy": 20.0,
        "operatingMarginTTM": 30.0,
        "peTTM": 25.0,
        "somethingElse": 1.0,
    },
    annual={
        "pe": yearly(20.0, 30.0, 40.0),
        "eps": yearly(6.0, 5.0, 4.0, 3.0, 2.0, 1.0),
        "salesPerShare": yearly(6.0, 5.0, 4.0, 3.0, 2.0, 1.0),
        "other": yearly(1.0),
    },
    quarterly={"fcfPerShareTTM": quarterly(3.0), "totalDebtToTotalAsset": quarterly(0.2)},
    surprises=[surprise(4.0)],
)


def with_metrics(**metrics: float | None) -> Fundamentals:
    """Return the sound company with other metrics."""
    return replace(SOUND, metrics={**SOUND.metrics, **metrics})


def earnings_on(ticker: str, day: date) -> EarningsDate:
    return EarningsDate(ticker, day, "amc", 4, 2026, 1.5, 2e9)


def news_item(number: int, days_ago: int = 1) -> NewsItem:
    published = NOW - timedelta(days=days_ago)
    return NewsItem(
        number, published, f"Headline {number}", "Wire", "Text", f"https://news/{number}", "company"
    )


@dataclass
class FakeCompanyProvider:
    """Serves prepared company data and records every request.

    `failures` holds per ticker the errors of its next requests, in order; the calendar of
    the whole market is under the empty name. An unknown ticker has no fundamentals.
    """

    fundamentals: Mapping[str, Fundamentals] = field(default_factory=dict)
    calendar: Sequence[EarningsDate] = ()
    news: Mapping[str, Sequence[NewsItem]] = field(default_factory=dict)
    gaps: Mapping[str, NewsGap] = field(default_factory=dict)
    failures: Mapping[str, Iterable[BaseException]] = field(default_factory=dict)
    requests: list[tuple] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._failures = {name: deque(errors) for name, errors in self.failures.items()}

    def fetch_fundamentals(self, ticker: str, *, retry: bool = True) -> Fundamentals:
        self.requests.append(("figures", ticker, retry))
        self._fail(ticker)
        if ticker not in self.fundamentals:
            raise NoCompanyDataError("nothing known")
        return self.fundamentals[ticker]

    def fetch_earnings_dates(
        self, start: date, end: date, ticker: str | None = None
    ) -> list[EarningsDate]:
        self.requests.append(("earnings", ticker, start, end))
        self._fail(ticker or "")
        return [
            entry
            for entry in self.calendar
            if start <= entry.date <= end and ticker in (None, entry.ticker)
        ]

    def fetch_news(self, ticker: str, start: date, end: date) -> CompanyNews:
        self.requests.append(("news", ticker, start, end))
        self._fail(ticker)
        return CompanyNews(list(self.news.get(ticker, ())), self.gaps.get(ticker))

    def _fail(self, name: str) -> None:
        if self._failures.get(name):
            raise self._failures[name].popleft()


MAKER = CompanyProfile(
    name="Maker Corporation",
    description="Maker Corp. makes tools. It sells them in the U.S. and Canada. It is old.",
    sector="Industrials",
    industry="Tools & Accessories",
    country="United States",
    employees=1200,
    market_value=3e9,
    website="https://maker.example",
)


@dataclass
class FakeProfileProvider:
    """Serves prepared company profiles and records every request, like `FakeCompanyProvider`.

    A ticker without a prepared profile has the one of `MAKER`, unless `strict` is set.
    """

    profiles: Mapping[str, CompanyProfile] = field(default_factory=dict)
    failures: Mapping[str, Iterable[BaseException]] = field(default_factory=dict)
    strict: bool = False
    requests: list[tuple[str, bool]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._failures = {name: deque(errors) for name, errors in self.failures.items()}

    def fail(self, ticker: str, *errors: BaseException) -> None:
        """Let the next requests for a ticker fail."""
        self._failures[ticker] = deque(errors)

    def fetch_profile(self, ticker: str, *, retry: bool = True) -> CompanyProfile:
        self.requests.append((ticker, retry))
        if self._failures.get(ticker):
            raise self._failures[ticker].popleft()
        if self.strict and ticker not in self.profiles:
            raise NoCompanyDataError("nothing known")
        return self.profiles.get(ticker, MAKER)
