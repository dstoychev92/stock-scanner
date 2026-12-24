"""The profile adapter, with `yfinance.Ticker` replaced.

The answers have the names and types that yfinance 1.9.0 returned on 2026-12-24.
"""

import logging
from collections import deque
from datetime import date
from types import SimpleNamespace

import pytest
import yfinance
from yfinance.exceptions import YFRateLimitError

from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.company.provider import (
    NoCompanyDataError,
    RateLimitedError,
    TemporaryCompanyDataError,
)
from stock_scanner.company.yahoo_profile import YahooProfileProvider
from stock_scanner.config import Settings
from stock_scanner.prices.yfinance_provider import YFINANCE_LOCK, YFinanceProvider
from tests.company_helpers import FakeClock

BERKSHIRE = {
    "symbol": "BRK-B",
    "quoteType": "EQUITY",
    "longName": "Berkshire Hathaway Inc.",
    "shortName": "Berkshire Hathaway Inc. New",
    "longBusinessSummary": " Berkshire Hathaway Inc. engages in insurance. ",
    "sector": "Financial Services",
    "industry": "Insurance - Diversified",
    "country": "United States",
    "fullTimeEmployees": 387800,
    "marketCap": 1243736047616,
    "currency": "USD",
    "website": "https://www.berkshirehathaway.com",
}
FUND = {"quoteType": "ETF", "shortName": "SPDR", "longBusinessSummary": "The trust.", "sector": ""}


class HttpError(Exception):
    """Like the error of the HTTP library that yfinance uses."""

    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP Error {status}: ")
        self.response = SimpleNamespace(status_code=status)


class FakeYahoo:
    """Answers in the given order and records the symbols that are asked for."""

    def __init__(self, *answers: dict[str, object] | Exception) -> None:
        self.answers = deque(answers)
        self.symbols: list[str] = []

    def __call__(self, symbol: str) -> "FakeYahoo":
        self.symbols.append(symbol)
        return self

    @property
    def info(self) -> dict[str, object]:
        answer = self.answers.popleft()
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def provider(small: Settings, clock: FakeClock) -> YahooProfileProvider:
    return YahooProfileProvider(
        small.company.profile, small.prices.yfinance, clock=clock, sleep=clock.sleep
    )


def answer_with(
    monkeypatch: pytest.MonkeyPatch, *answers: dict[str, object] | Exception
) -> FakeYahoo:
    yahoo = FakeYahoo(*answers)
    monkeypatch.setattr(yfinance, "Ticker", yahoo)
    return yahoo


def test_all_fields(provider: YahooProfileProvider, monkeypatch: pytest.MonkeyPatch) -> None:
    yahoo = answer_with(monkeypatch, BERKSHIRE)
    assert provider.fetch_profile("BRK.B") == CompanyProfile(
        name="Berkshire Hathaway Inc.",
        description="Berkshire Hathaway Inc. engages in insurance.",
        sector="Financial Services",
        industry="Insurance - Diversified",
        country="United States",
        employees=387800,
        market_value=1243736047616,
        website="https://www.berkshirehathaway.com",
    )
    assert yahoo.symbols == ["BRK-B"]


def test_missing_fields(provider: YahooProfileProvider, monkeypatch: pytest.MonkeyPatch) -> None:
    odd = {**FUND, "marketCap": float("nan"), "fullTimeEmployees": 0, "website": None}
    answer_with(monkeypatch, FUND, odd)
    for _ in range(2):
        assert provider.fetch_profile("SPY") == CompanyProfile(
            name="SPDR", description="The trust."
        )


def test_a_market_value_in_another_currency_is_unknown(
    provider: YahooProfileProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    answer_with(monkeypatch, {**BERKSHIRE, "currency": "EUR"})
    assert provider.fetch_profile("X").market_value is None


@pytest.mark.parametrize("answer", [HttpError(404), {}, {"trailingPegRatio": None}])
def test_an_unknown_ticker_is_asked_for_once(
    provider: YahooProfileProvider,
    monkeypatch: pytest.MonkeyPatch,
    answer: dict[str, object] | Exception,
) -> None:
    yahoo = answer_with(monkeypatch, answer)
    with pytest.raises(NoCompanyDataError, match="does not know"):
        provider.fetch_profile("NOPE")
    assert len(yahoo.symbols) == 1


def test_a_temporary_failure_is_tried_again(
    provider: YahooProfileProvider, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
) -> None:
    yahoo = answer_with(monkeypatch, HttpError(503), ConnectionError("no"), BERKSHIRE)
    assert provider.fetch_profile("BRK.B").employees == 387800
    assert len(yahoo.symbols) == 3
    assert clock.sleeps == [5, 15]


def test_the_last_failure_is_raised(
    provider: YahooProfileProvider, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
) -> None:
    yahoo = answer_with(monkeypatch, *[YFRateLimitError() for _ in range(5)])
    with pytest.raises(RateLimitedError):
        provider.fetch_profile("A")
    assert len(yahoo.symbols) == 4
    clock.sleeps.clear()
    with pytest.raises(RateLimitedError):
        provider.fetch_profile("A", retry=False)
    assert len(yahoo.symbols) == 5
    assert clock.sleeps == [1]


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (HttpError(500), "Yahoo answered with status 500"),
        (ConnectionError("https://address"), r"the request to Yahoo failed \(ConnectionError\)"),
    ],
)
def test_the_reason_quotes_no_request(
    provider: YahooProfileProvider, monkeypatch: pytest.MonkeyPatch, error: Exception, text: str
) -> None:
    answer_with(monkeypatch, error)
    with pytest.raises(TemporaryCompanyDataError, match=f"^{text}$"):
        provider.fetch_profile("A", retry=False)


def test_requests_are_spread(
    provider: YahooProfileProvider, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
) -> None:
    answer_with(monkeypatch, *[BERKSHIRE] * 4)
    provider.fetch_profile("A")
    assert clock.sleeps == []
    clock.now += 0.4
    provider.fetch_profile("B")
    assert clock.sleeps == [pytest.approx(0.6)]
    clock.now += 5
    provider.fetch_profile("C")
    assert len(clock.sleeps) == 1


@pytest.mark.usefixtures("provider")
def test_yfinance_is_configured(small: Settings) -> None:
    assert small.prices.yfinance.cache_dir.is_dir()
    assert yfinance.config.debug.hide_exceptions is False
    assert logging.getLogger("yfinance").level == logging.WARNING


def test_one_thread_uses_yfinance_at_a_time(
    provider: YahooProfileProvider, small: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[bool] = []

    class Watched(FakeYahoo):
        @property
        def info(self) -> dict[str, object]:
            held.append(YFINANCE_LOCK.locked())
            return BERKSHIRE

        def get_history_metadata(self) -> dict[str, object]:
            held.append(YFINANCE_LOCK.locked())
            return {"regularMarketPrice": 1.0, "regularMarketTime": 0}

    def download(*_: object, **__: object) -> None:
        held.append(YFINANCE_LOCK.locked())

    monkeypatch.setattr(yfinance, "Ticker", Watched())
    monkeypatch.setattr(yfinance, "download", download)
    prices = YFinanceProvider(small.prices.yfinance)
    provider.fetch_profile("A")
    prices.fetch_quote("A")
    prices.fetch_daily(["A"], date(2024, 6, 13), date(2024, 6, 14))
    assert held == [True, True, True]
    assert not YFINANCE_LOCK.locked()
