"""The interface of the source of company profiles.

It is apart from `CompanyDataProvider`, because another source fills it, which needs no key.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class CompanyProfile:
    """What a company does, how large it is and where it is. Every part can be missing.

    Attributes:
        name: The company's full name.
        description: What it does, as the source describes it.
        sector: Its sector, by the source's own division.
        industry: Its industry, by the same division.
        country: The country of its head office.
        employees: Number of full-time employees.
        market_value: The value of all its shares in USD.
        website: Its web address as the source gives it.
    """

    name: str | None = None
    description: str | None = None
    sector: str | None = None
    industry: str | None = None
    country: str | None = None
    employees: int | None = None
    market_value: float | None = None
    website: str | None = None

    @property
    def link(self) -> str | None:
        """The website if it is the address of a web page, so that it can be shown as a link."""
        is_web = self.website is not None and self.website.startswith(("https://", "http://"))
        return self.website if is_web else None


class CompanyProfileProvider(Protocol):
    """A source of company profiles. Tickers are canonical (`BRK.B`)."""

    def fetch_profile(self, ticker: str, *, retry: bool = True) -> CompanyProfile:
        """Fetch the profile of one company; without `retry` with a single attempt.

        A fund, or a company that the source says little about, has a profile with missing
        parts.

        Raises:
            CompanyDataError: `NoCompanyDataError` if the source does not know the ticker,
                `RateLimitedError` or `TemporaryCompanyDataError` after a failure.
        """
        ...
