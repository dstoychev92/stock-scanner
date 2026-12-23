"""The Finnhub adapter against recorded, shortened answers. Texts of news are invented."""

import json
from collections import deque
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from requests.adapters import BaseAdapter

from stock_scanner.company.finnhub_provider import FinnhubProvider
from stock_scanner.company.provider import (
    AccessDeniedError,
    CompanyDataError,
    EarningsDate,
    KeyRefusedError,
    NoCompanyDataError,
    NotAuthorisedError,
    RateLimitedError,
    SeriesPoint,
    TemporaryCompanyDataError,
)
from stock_scanner.config import Settings
from tests.company_helpers import FakeClock

SAMPLES = Path(__file__).parent / "fixtures" / "finnhub"
KEY = "fake-key-for-tests"
Answer = tuple[int, object, dict[str, str]] | requests.RequestException


def sample(name: str) -> object:
    return json.loads((SAMPLES / f"{name}.json").read_text())


def ok(document: object) -> Answer:
    return 200, document, {}


class FakeTransport(BaseAdapter):
    """Answers requests from a list and keeps them as they would be sent."""

    def __init__(self, answers: list[Answer]) -> None:
        super().__init__()
        self.answers = deque(answers)
        self.requests: list[requests.PreparedRequest] = []

    def send(self, request: requests.PreparedRequest, **options: object) -> requests.Response:
        self.requests.append(request)
        answer = self.answers.popleft()
        if isinstance(answer, requests.RequestException):
            raise answer
        response = requests.Response()
        response.request, response.url = request, request.url
        response.status_code = answer[0]
        body = answer[1]
        response._content = (body if isinstance(body, str) else json.dumps(body)).encode()
        response.headers.update(answer[2])
        return response

    def close(self) -> None:
        pass


class Finnhub:
    """A provider on a fake transport and a fake clock."""

    def __init__(self, settings: Settings, answers: list[Answer], **changes: object) -> None:
        self.clock = FakeClock()
        self.transport = FakeTransport(answers)
        session = requests.Session()
        session.mount("https://", self.transport)
        self.provider = FinnhubProvider(
            settings.company.finnhub.model_copy(update=changes),
            KEY,
            session=session,
            clock=self.clock,
            sleep=self.clock.sleep,
        )

    @property
    def queries(self) -> list[dict[str, list[str]]]:
        return [parse_qs(urlsplit(request.url).query) for request in self.transport.requests]


def test_fundamentals_of_a_bank(settings: Settings) -> None:
    finnhub = Finnhub(settings, [ok(sample("metric_JPM")), ok(sample("earnings_JPM"))])
    result = finnhub.provider.fetch_fundamentals("JPM")
    assert result.metrics["revenueGrowthTTMYoy"] == 108.9793
    assert result.metrics["peTTM"] == 12.3135
    assert result.annual["pe"][0] == SeriesPoint(date(2025, 12, 31), 15.376)
    assert "eps" not in result.annual
    assert result.quarterly["fcfPerShareTTM"][0].value == -31.6911
    newest = result.surprises[0]
    assert (newest.period, newest.percent) == (date(2026, 9, 30), -6.5123)
    paths = [urlsplit(request.url).path for request in finnhub.transport.requests]
    assert paths == ["/api/v1/stock/metric", "/api/v1/stock/earnings"]
    assert finnhub.queries == [{"symbol": ["JPM"], "metric": ["all"]}, {"symbol": ["JPM"]}]


def test_the_key_is_sent_in_the_header_and_not_in_the_address(settings: Settings) -> None:
    finnhub = Finnhub(settings, [ok(sample("earnings_calendar")), ok([])])
    finnhub.provider.fetch_earnings_dates(date(2027, 2, 1), date(2027, 2, 2))
    finnhub.provider.fetch_news("AAPL", date(2026, 12, 1), date(2026, 12, 2))
    for request in finnhub.transport.requests:
        assert request.headers["X-Finnhub-Token"] == KEY
        assert KEY not in request.url


def test_series_are_sorted_and_odd_values_are_missing(settings: Settings) -> None:
    points = [{"period": "2024-12-31", "v": "n/a"}, {"period": "2025-12-31", "v": 2}]
    metric = {"metric": {"peTTM": None, "beta": True}, "series": {"annual": {"pe": points}}}
    result = Finnhub(settings, [ok(metric), ok(None)]).provider.fetch_fundamentals("AAA")
    assert result.metrics == {"peTTM": None, "beta": None}
    assert [point.value for point in result.annual["pe"]] == [2, None]
    assert list(result.surprises) == []


def test_an_empty_document_means_no_data(settings: Settings) -> None:
    finnhub = Finnhub(settings, [ok(sample("metric_unknown"))])
    with pytest.raises(NoCompanyDataError):
        finnhub.provider.fetch_fundamentals("ZZZZQ")
    assert len(finnhub.transport.requests) == 1


@pytest.mark.parametrize(("status", "kind"), [(401, KeyRefusedError), (403, AccessDeniedError)])
def test_a_refusal_is_not_tried_again(
    settings: Settings, status: int, kind: type[NotAuthorisedError]
) -> None:
    finnhub = Finnhub(settings, [(status, {"error": "no"}, {})])
    with pytest.raises(NotAuthorisedError) as error:
        finnhub.provider.fetch_fundamentals("AAPL")
    assert type(error.value) is kind
    assert finnhub.clock.sleeps == []


def limited(finnhub_reset: float) -> Answer:
    return 429, {}, {"X-Ratelimit-Remaining": "0", "X-Ratelimit-Reset": str(int(finnhub_reset))}


def test_too_many_requests_waits_until_the_reset(settings: Settings) -> None:
    reset = FakeClock().start + 40
    finnhub = Finnhub(settings, [limited(reset), ok(sample("news"))])
    assert finnhub.provider.fetch_news("AAPL", date(2026, 12, 1), date(2026, 12, 23))
    assert finnhub.clock.now == reset


def test_too_many_requests_again_and_again_is_reported(settings: Settings) -> None:
    past = FakeClock().start - 10  # the computer's clock is ahead of the server's
    finnhub = Finnhub(settings, [limited(past)] * 4)
    with pytest.raises(RateLimitedError):
        finnhub.provider.fetch_news("AAPL", date(2026, 12, 1), date(2026, 12, 23))
    # The waits grow all the same: 2, 6 and 18 seconds.
    assert finnhub.clock.now - finnhub.clock.start == 26


def test_without_a_reset_time_it_waits_a_minute(settings: Settings) -> None:
    finnhub = Finnhub(settings, [(429, {}, {}), ok([])])
    finnhub.provider.fetch_news("AAPL", date(2026, 12, 1), date(2026, 12, 23))
    assert finnhub.clock.now - finnhub.clock.start == 60


def test_the_last_call_of_a_minute_holds_the_next_one_back(settings: Settings) -> None:
    clock = FakeClock()
    last = {"X-Ratelimit-Remaining": "0", "X-Ratelimit-Reset": str(int(clock.start + 15))}
    finnhub = Finnhub(settings, [(200, [], last), ok([])])
    day = date(2026, 12, 1)
    finnhub.provider.fetch_news("AAPL", day, day)
    assert finnhub.clock.sleeps == []
    finnhub.provider.fetch_news("AAPL", day, day)
    assert finnhub.clock.sleeps == [15]


@pytest.mark.parametrize(
    "answer",
    [
        (500, "", {}),
        (302, "", {"Location": "https://elsewhere.test/"}),
        (200, "<html>", {}),
        requests.ConnectionError(f"https://finnhub.io?token={KEY}"),
        requests.Timeout("slow"),
    ],
)
def test_a_temporary_failure_is_tried_again_and_then_reported(
    settings: Settings, answer: Answer, caplog: pytest.LogCaptureFixture
) -> None:
    start, end = date(2027, 2, 1), date(2027, 2, 2)
    works = Finnhub(settings, [answer, answer, ok(sample("earnings_calendar"))])
    fails = Finnhub(settings, [answer] * 4)
    assert works.provider.fetch_earnings_dates(start, end)
    with pytest.raises(TemporaryCompanyDataError) as error:
        fails.provider.fetch_earnings_dates(start, end)
    assert KEY not in str(error.value) + caplog.text


@pytest.mark.parametrize("document", [{"unexpected": 1}, [], {"earningsCalendar": [{"date": 5}]}])
def test_an_answer_with_another_shape_is_reported(settings: Settings, document: object) -> None:
    finnhub = Finnhub(settings, [ok(document)])
    with pytest.raises(TemporaryCompanyDataError, match="unexpected shape"):
        finnhub.provider.fetch_earnings_dates(date(2027, 2, 1), date(2027, 2, 2))


def test_waits_between_tries_grow_and_a_single_attempt_has_none(settings: Settings) -> None:
    finnhub = Finnhub(settings, [(500, "", {})] * 5)
    with pytest.raises(TemporaryCompanyDataError, match="status 500"):
        finnhub.provider.fetch_fundamentals("AAA")
    assert finnhub.clock.sleeps == [2, 6, 18]
    with pytest.raises(TemporaryCompanyDataError):
        finnhub.provider.fetch_fundamentals("AAA", retry=False)
    assert finnhub.clock.sleeps == [2, 6, 18]
    assert not finnhub.transport.answers


def test_never_more_calls_than_configured_in_a_minute(settings: Settings) -> None:
    finnhub = Finnhub(settings, [ok([])] * 6, calls_per_minute=5)
    day = date(2026, 12, 1)
    for _ in range(6):
        finnhub.provider.fetch_news("AAA", day, day)
    assert finnhub.clock.sleeps == [60]


def test_the_market_calendar_lists_both_share_classes(settings: Settings) -> None:
    finnhub = Finnhub(settings, [ok(sample("earnings_calendar"))])
    dates = finnhub.provider.fetch_earnings_dates(date(2027, 1, 28), date(2027, 2, 2))
    assert [(entry.ticker, str(entry.date), entry.hour) for entry in dates] == [
        ("MOG.A", "2027-01-28", None),
        ("GOOG", "2027-02-02", "amc"),
        ("GOOGL", "2027-02-02", "amc"),
    ]
    assert dates[2] == EarningsDate("GOOGL", date(2027, 2, 2), "amc", 4, 2026, 3.2349, 146432946094)
    assert "symbol" not in finnhub.queries[0]


def test_one_company_keeps_the_ticker_that_was_asked_for(settings: Settings) -> None:
    finnhub = Finnhub(settings, [ok(sample("earnings_calendar_BRK.B"))])
    [entry] = finnhub.provider.fetch_earnings_dates(date(2026, 12, 23), date(2027, 4, 22), "BRK.B")
    assert (entry.ticker, entry.date) == ("BRK.B", date(2027, 2, 26))
    assert finnhub.queries == [{"symbol": ["BRK.B"], "from": ["2026-12-23"], "to": ["2027-04-22"]}]


def calendar(*days: int) -> Answer:
    entries = [{"symbol": f"S{day}", "date": f"2027-02-{day:02}"} for day in days]
    return ok({"earningsCalendar": entries})


def test_a_full_calendar_is_asked_for_in_smaller_pieces(settings: Settings) -> None:
    # Three entries are a full answer: the earliest dates are missing from it.
    answers = [calendar(3, 4, 5), calendar(1, 2), calendar(4, 5, 5), calendar(4), calendar(5, 5, 5)]
    finnhub = Finnhub(settings, answers, calendar_max_entries=3)
    dates = finnhub.provider.fetch_earnings_dates(date(2027, 2, 1), date(2027, 2, 5))
    assert [entry.date.day for entry in dates] == [1, 2, 4, 5, 5, 5]
    asked = [(query["from"][0][-2:], query["to"][0][-2:]) for query in finnhub.queries]
    assert asked == [("01", "05"), ("01", "03"), ("04", "05"), ("04", "04"), ("05", "05")]


def test_news(settings: Settings) -> None:
    finnhub = Finnhub(settings, [ok(sample("news"))])
    items = finnhub.provider.fetch_news("AAPL", date(2026, 11, 23), date(2026, 12, 23))
    assert [item.provider_id for item in items] == [144848922, 144847794]
    first = items[0]
    assert first.published_at == datetime(2026, 12, 23, 15, 33, 54, tzinfo=UTC)
    assert (first.headline, first.source) == ("An invented headline", "Yahoo")
    assert first.url.startswith("https://finnhub.io/api/news?id=")
    assert items[0].published_at - items[1].published_at > timedelta(hours=1)


def test_all_errors_have_one_base() -> None:
    for kind in (NotAuthorisedError, RateLimitedError, NoCompanyDataError):
        assert issubclass(kind, CompanyDataError)
