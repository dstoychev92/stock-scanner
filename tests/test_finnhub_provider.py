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
    CompanyNews,
    EarningsDate,
    KeyRefusedError,
    NewsGap,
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
    assert finnhub.provider.fetch_news("AAPL", date(2026, 12, 1), date(2026, 12, 23)).items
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
    news = finnhub.provider.fetch_news("AAPL", date(2026, 11, 23), date(2026, 12, 23))
    items = news.items
    assert news.gap is None
    assert [item.provider_id for item in items] == [144848922, 144847794]
    first = items[0]
    assert first.published_at == datetime(2026, 12, 23, 15, 33, 54, tzinfo=UTC)
    assert (first.headline, first.source) == ("An invented headline", "Yahoo")
    assert first.url.startswith("https://finnhub.io/api/news?id=")
    assert items[0].published_at - items[1].published_at > timedelta(hours=1)


def stories(*items: tuple[int, int]) -> Answer:
    """An answer with items of (id, day of December 2026), each published at that many minutes
    after noon."""
    return ok(
        [
            {
                "id": number,
                "datetime": int(datetime(2026, 12, day, 12, number % 60, tzinfo=UTC).timestamp()),
                "headline": f"Headline {number}",
            }
            for number, day in items
        ]
    )


def december_news(
    settings: Settings, answers: list[Answer], **changes: object
) -> tuple[Finnhub, CompanyNews]:
    """Ask for the news of the 1st to the 10th, when three items are a full answer."""
    finnhub = Finnhub(settings, answers, **{"news_full_answer": 3, **changes})
    return finnhub, finnhub.provider.fetch_news("AAPL", date(2026, 12, 1), date(2026, 12, 10))


def ids(news: CompanyNews) -> list[int]:
    return [item.provider_id for item in news.items]


def last_days(finnhub: Finnhub) -> list[str]:
    assert {query["from"][0] for query in finnhub.queries} == {"2026-12-01"}
    return [query["to"][0][-2:] for query in finnhub.queries]


def test_the_older_news_is_asked_for_after_a_full_answer(settings: Settings) -> None:
    # The day of the oldest item is asked for again, and answers with two items once more.
    answers = [stories((9, 10), (8, 9), (7, 8)), stories((7, 8), (6, 8))]
    finnhub, news = december_news(settings, answers)
    assert (ids(news), news.gap) == ([9, 8, 7, 6], None)
    assert last_days(finnhub) == ["10", "08"]


def test_news_in_three_pieces(settings: Settings) -> None:
    answers = [
        stories((9, 10), (8, 9), (7, 8)),
        stories((7, 8), (6, 7), (5, 5)),
        stories((5, 5), (4, 2)),
    ]
    finnhub, news = december_news(settings, answers, calls_per_minute=2)
    assert (ids(news), news.gap) == ([9, 8, 7, 6, 5, 4], None)
    assert last_days(finnhub) == ["10", "08", "05"]
    # The third call had to wait for its turn.
    assert finnhub.clock.sleeps == [60]


def day_of_december(*days: int) -> tuple[date, ...]:
    return tuple(date(2026, 12, day) for day in days)


def test_the_walk_goes_on_past_a_full_day(settings: Settings) -> None:
    answers = [
        stories((9, 9), (8, 8), (7, 8)),
        stories((8, 8), (7, 8), (6, 8)),
        stories((5, 7), (4, 2)),
    ]
    finnhub, news = december_news(settings, answers)
    assert ids(news) == [9, 8, 7, 6, 5, 4]
    assert last_days(finnhub) == ["10", "08", "07"]
    assert news.gap == NewsGap(incomplete_days=day_of_december(8))


def test_two_full_days_in_a_row(settings: Settings) -> None:
    answers = [
        stories((12, 10), (11, 10), (10, 10)),
        stories((9, 9), (8, 9), (7, 9)),
        stories((6, 8), (5, 3)),
    ]
    finnhub, news = december_news(settings, answers)
    assert ids(news) == [12, 11, 10, 9, 8, 7, 6, 5]
    assert last_days(finnhub) == ["10", "09", "08"]
    assert news.gap == NewsGap(incomplete_days=day_of_december(9, 10))


def test_a_full_first_day_of_the_period(settings: Settings) -> None:
    answers = [stories((9, 9), (8, 5), (7, 1)), stories((7, 1), (6, 1), (5, 1))]
    # The limit is reached with the last day, so nothing older was left to ask for.
    finnhub, news = december_news(settings, answers, news_max_calls=2)
    assert last_days(finnhub) == ["10", "01"]
    assert news.gap == NewsGap(incomplete_days=day_of_december(1))


def test_the_limit_of_calls_while_walking_day_by_day(settings: Settings) -> None:
    answers = [stories((day, day), (day + 20, day), (day + 40, day)) for day in (10, 9, 8)]
    finnhub, news = december_news(settings, answers, news_max_calls=3)
    assert last_days(finnhub) == ["10", "09", "08"]
    assert len(news.items) == 9
    assert news.gap == NewsGap(
        incomplete_days=day_of_december(8, 9, 10),
        complete_from=datetime(2026, 12, 8, 12, 8, tzinfo=UTC),
        reason="the source cuts long answers off, and there is more news than 3 answers hold",
    )


def test_an_error_after_a_full_day(settings: Settings) -> None:
    answers = [stories((9, 10), (8, 10), (7, 10)), (401, {}, {})]
    _, news = december_news(settings, answers)
    assert ids(news) == [9, 8, 7]
    assert news.gap is not None
    assert news.gap.incomplete_days == day_of_december(10)
    assert news.gap.complete_from == datetime(2026, 12, 10, 12, 7, tzinfo=UTC)
    assert "refused the key" in str(news.gap.reason)


def test_a_busy_day_that_was_complete_is_reported_all_the_same(settings: Settings) -> None:
    """Its answer cannot be told from one that was cut off slightly below the maximum."""
    busy = stories(*((number, 10) for number in range(1000, 1220)))
    finnhub, news = december_news(settings, [busy, stories((5, 9))], news_full_answer=200)
    assert last_days(finnhub) == ["10", "09"]
    assert len(news.items) == 221
    assert news.gap == NewsGap(incomplete_days=day_of_december(10))


def test_the_limit_of_calls_for_news(settings: Settings) -> None:
    answers = [stories((9, 10), (8, 9), (7, 8)), stories((7, 8), (6, 7), (5, 5))]
    finnhub, news = december_news(settings, answers, news_max_calls=2)
    assert ids(news) == [9, 8, 7, 6, 5]
    assert len(finnhub.queries) == 2
    assert news.gap is not None
    assert news.gap.complete_from == datetime(2026, 12, 5, 12, 5, tzinfo=UTC)
    assert "more news than 2 answers hold" in news.gap.reason


def test_an_answer_slightly_below_the_maximum_counts_as_cut_off(settings: Settings) -> None:
    # Finnhub sends 250 items at most, but cut-off answers were seen with 249 and 247.
    newest = [(number, 9) for number in range(1000, 1248)] + [(500, 6)]
    answers = [stories(*newest), stories((500, 6), (400, 3))]
    finnhub, news = december_news(settings, answers, news_full_answer=200)
    assert last_days(finnhub) == ["10", "06"]
    assert (len(news.items), news.gap) == (250, None)


def test_a_long_answer_that_was_complete_costs_one_more_request(settings: Settings) -> None:
    everything = [(number, 9) for number in range(1000, 1219)] + [(500, 6)]
    answers = [stories(*everything), stories((500, 6))]
    finnhub, news = december_news(settings, answers, news_full_answer=200)
    assert last_days(finnhub) == ["10", "06"]
    assert (len(news.items), news.gap) == (220, None)


@pytest.mark.parametrize(
    ("failures", "reason"),
    [
        ([(500, "", {})] * 4, "status 500"),
        ([(401, {}, {})], "refused the key"),
        ([ok([{"id": "x"}])], "unexpected shape"),
    ],
)
def test_an_error_on_a_later_piece_keeps_the_first(
    settings: Settings, failures: list[Answer], reason: str
) -> None:
    _, news = december_news(settings, [stories((9, 10), (8, 9), (7, 8)), *failures])
    assert ids(news) == [9, 8, 7]
    assert news.gap is not None
    assert news.gap.complete_from == datetime(2026, 12, 8, 12, 7, tzinfo=UTC)
    assert reason in news.gap.reason


def test_all_errors_have_one_base() -> None:
    for kind in (NotAuthorisedError, RateLimitedError, NoCompanyDataError):
        assert issubclass(kind, CompanyDataError)
