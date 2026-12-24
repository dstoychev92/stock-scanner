"""A small market with a stored scan, and fakes, for the tests of the check on demand."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from stock_scanner.api_keys import ApiKeyError
from stock_scanner.check.result import CheckResult
from stock_scanner.check.run import CheckSources, check_stock
from stock_scanner.company.provider import NewsItem
from stock_scanner.config import Settings
from stock_scanner.explain.selection import SelectedModel
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.provider import Quote
from tests.company_helpers import SOUND, FakeCompanyProvider, FakeProfileProvider
from tests.explain_helpers import GOOD_ANSWER, FakeModel
from tests.helpers import FakeProvider, bars_from_closes

# After the close of Friday 2024-06-14, the date of the stored scan.
FRIDAY_EVENING = datetime(2024, 6, 14, 22, 0, tzinfo=UTC)
MONDAY_EVENING = datetime(2024, 6, 17, 22, 0, tzinfo=UTC)
THURSDAY = date(2024, 6, 13)

# Passes the checks for a stock whose newest news item belongs to that Thursday.
GOOD_CHECK: dict[str, Any] = {
    **GOOD_ANSWER,
    "what_happened": [{"title": "Order", "text": "An order was won.", "news_ids": ["N1"]}],
    "price_reaction": [{"text": "It coincided with a rise.", "sessions": ["2024-06-13"]}],
    "what_to_watch": ["The next report."],
}


def story(number: int, published: str) -> NewsItem:
    """A news item published at a time in UTC."""
    moment = datetime.fromisoformat(published).replace(tzinfo=UTC)
    link = f"https://news/{number}"
    return NewsItem(number, moment, f"Headline {number}", "Wire", "Text", link, "company")


# Before the open of the Thursday.
STORY = story(1, "2024-06-13 12:00")


def market_bars(settings: Settings) -> dict[str, pd.DataFrame]:
    """Bars on the real sessions until four weeks after the scan. EXTRA is in no list."""
    sessions = MarketCalendar(settings.market).sessions_between(
        date(2023, 4, 24), date(2024, 7, 12)
    )
    count = len(sessions)

    def bars(closes: Sequence[float], volume: float = 1_000_000.0) -> pd.DataFrame:
        frame = bars_from_closes(closes).assign(volume=volume)
        return frame.set_axis(pd.DatetimeIndex(sessions, name="date"))

    return {
        "AAA": bars([100.0 + day for day in range(count)]),
        "BBB": bars([50.0] * count),
        "CCC": bars([50.0] * count),
        "DDD": bars([50.0] * count, volume=1.0),
        "EXTRA": bars([200.0 + day for day in range(count)]),
        "SPY": bars([100.0 + day for day in range(count)]),
        "^VIX": bars([15.0 + day % 10 for day in range(count)]),
    }


@dataclass
class CheckWorld:
    """Stored data, and sources that a test can change between two checks."""

    settings: Settings
    folder: Path
    prices: FakeProvider
    model: FakeModel = field(default_factory=lambda: FakeModel(good=GOOD_CHECK))
    company: FakeCompanyProvider | None = field(
        default_factory=lambda: FakeCompanyProvider(
            fundamentals={"AAA": SOUND, "EXTRA": SOUND}, news={"AAA": [STORY], "DDD": [STORY]}
        )
    )
    profiles: FakeProfileProvider = field(default_factory=FakeProfileProvider)
    costs: bool = False

    def sources(self) -> CheckSources:
        """What a check works with; the company source of None stands for a missing key."""

        def company(_: Settings) -> FakeCompanyProvider:
            if self.company is None:
                raise ApiKeyError("FINNHUB_API_KEY is not set.")
            return self.company

        return CheckSources(self.prices, company, self.select_model, lambda _: self.profiles)

    def select_model(self, settings: Settings) -> SelectedModel:
        prices = next(iter(settings.explain.models.values())).model_copy(
            update={"input_price": 500.0, "output_price": 0.0}
        )
        return SelectedModel(
            "anthropic", "fake-1", "medium", prices if self.costs else None, self.model
        )

    def check(
        self, ticker: str = "AAA", now: datetime = FRIDAY_EVENING, *, refresh: bool = False
    ) -> CheckResult:
        return check_stock(
            ticker,
            self.settings,
            self.sources(),
            refresh=refresh,
            now=lambda: now,
            directory=self.folder,
        )

    def with_news(self, **news: Sequence[NewsItem]) -> None:
        """Let the company source serve other news."""
        assert self.company is not None
        self.company = replace(self.company, news=news)

    def with_quotes(self, **quotes: Quote) -> None:
        served: Mapping[str, Quote] = quotes
        self.prices.quotes = served
