"""The interface every source of company data implements."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol


class CompanyDataError(Exception):
    """A request for company data failed."""


class NotAuthorisedError(CompanyDataError):
    """The provider refused the request: see the two kinds below."""


class KeyRefusedError(NotAuthorisedError):
    """The provider does not accept the key, so no request can succeed."""


class AccessDeniedError(NotAuthorisedError):
    """The key works, but its plan does not cover this request, for example a foreign stock."""


class RateLimitedError(CompanyDataError):
    """The provider still answered "too many requests" after waiting."""


class NoCompanyDataError(CompanyDataError):
    """The provider answered, but knows nothing about the ticker."""


class TemporaryCompanyDataError(CompanyDataError):
    """A network error, a server error or an unreadable answer, also after retries."""


@dataclass(frozen=True)
class SeriesPoint:
    """The value of one reporting period; None if the provider has none for it."""

    period: date
    value: float | None


@dataclass(frozen=True)
class EarningsSurprise:
    """The reported result of one quarter against the estimate. `percent` is 5.0 for 5%."""

    period: date
    actual: float | None
    estimate: float | None
    percent: float | None


@dataclass(frozen=True)
class Fundamentals:
    """The fundamentals of one company as the provider has them, newest periods first.

    The names in the mappings are those of Finnhub's metric document; another provider
    has to translate its own. `stock_scanner/company/figures.py` lists the ones in use.

    Attributes:
        metrics: Current values by name; percentages are 5.0 for 5%.
        annual: Series per fiscal year by name.
        quarterly: Series per quarter by name.
        surprises: The last reported quarters.
    """

    metrics: Mapping[str, float | None] = field(default_factory=dict)
    annual: Mapping[str, Sequence[SeriesPoint]] = field(default_factory=dict)
    quarterly: Mapping[str, Sequence[SeriesPoint]] = field(default_factory=dict)
    surprises: Sequence[EarningsSurprise] = ()


@dataclass(frozen=True)
class EarningsDate:
    """One entry of the earnings calendar.

    `hour` is `bmo` (before the market opens), `amc` (after it closes), `dmh` (during
    market hours) or None if unknown. `quarter` and `year` are the fiscal ones.
    """

    ticker: str
    date: date
    hour: str | None
    quarter: int | None
    year: int | None
    eps_estimate: float | None
    revenue_estimate: float | None


@dataclass(frozen=True)
class NewsItem:
    """One news item about a company. `provider_id` is the provider's own number for it."""

    provider_id: int
    published_at: datetime
    headline: str
    source: str
    summary: str
    url: str
    category: str

    @property
    def link(self) -> str | None:
        """The address if it is one of a web page, so that it can be shown as a link."""
        return self.url if self.url.startswith(("https://", "http://")) else None


@dataclass(frozen=True)
class NewsGap:
    """What may be missing in the news of a requested period.

    Attributes:
        incomplete_days: Days (UTC) with so much news that some of their older items may be
            missing, the earliest first.
        complete_from: Set if the older part of the period could not be fetched: the news before
            this moment is missing or incomplete.
        reason: Why it could not; None if `complete_from` is None.
    """

    incomplete_days: tuple[date, ...] = ()
    complete_from: datetime | None = None
    reason: str | None = None


@dataclass(frozen=True)
class CompanyNews:
    """The news of one company, newest first; `gap` is None if the whole period is covered."""

    items: list[NewsItem]
    gap: NewsGap | None = None


class CompanyDataProvider(Protocol):
    """A source of company data. Tickers are canonical (`BRK.B`) in requests and results.

    Every method raises a `CompanyDataError`: `KeyRefusedError`, `AccessDeniedError`,
    `RateLimitedError` or `TemporaryCompanyDataError`.
    """

    def fetch_fundamentals(self, ticker: str, *, retry: bool = True) -> Fundamentals:
        """Fetch the fundamentals of one company; without `retry` with a single attempt.

        Raises:
            NoCompanyDataError: If the provider knows nothing about the ticker.
        """
        ...

    def fetch_earnings_dates(
        self, start: date, end: date, ticker: str | None = None
    ) -> list[EarningsDate]:
        """Fetch the earnings calendar from `start` to `end`, both inclusive, by date.

        It is the calendar of the whole market, or of one company if `ticker` is given.
        """
        ...

    def fetch_news(self, ticker: str, start: date, end: date) -> CompanyNews:
        """Fetch the news of one company from `start` to `end`, both inclusive, newest first.

        If only a part of it can be fetched, the result says what may be missing.
        """
        ...
