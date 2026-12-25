"""The check on demand in the web API, with fakes for everything outside."""

import re
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from stock_scanner.api import routes
from stock_scanner.api.app import create_app
from stock_scanner.check.texts import (
    NO_SCAN_TEXT,
    ORIGIN_NOTES,
    QUOTE_NOTE,
    REACTION_NOTE,
    SCAN_RUNNING_TEXT,
    SWITCHED_OFF_TEXT,
    UNRATED_TEXT,
    left_out_text,
)
from stock_scanner.explain.provider import ModelRefusalError
from stock_scanner.explain.selection import ModelFactory, make_explanation_model
from stock_scanner.explain.texts import SAMPLE_MARKER
from stock_scanner.locks import PIPELINE_LOCK, file_lock
from stock_scanner.prices.provider import Quote
from stock_scanner.rating import rating_color
from stock_scanner.strategies import STRATEGIES
from tests.check_helpers import FRIDAY_EVENING, MONDAY_EVENING, STORY, CheckWorld, story
from tests.explain_helpers import FakeModel
from tests.helpers import tune

HOUR = timedelta(hours=1)


class CheckClient:
    """The API on the small market, at a time that a test can change."""

    def __init__(self, world: CheckWorld, model: ModelFactory | None = None) -> None:
        self.now = FRIDAY_EVENING
        sources = world.sources()
        app = create_app(
            world.settings,
            make_provider=lambda _: world.prices,
            make_company=lambda settings: world.sources().company(settings),
            make_explanations=model or sources.model,
            make_profiles=lambda _: world.profiles,
            universe_dir=world.folder,
            web_dist=world.folder / "dist",
        )
        self.http = TestClient(app, base_url="http://127.0.0.1")

    def post(self, ticker: str = "AAA", *, refresh: bool = False) -> Response:
        return self.http.post(f"/api/stocks/{ticker}/check", json={"refresh": refresh})

    def check(self, ticker: str = "AAA", *, refresh: bool = False) -> dict[str, Any]:
        response = self.post(ticker, refresh=refresh)
        assert response.status_code == 200, response.text
        return response.json()

    def stored(self, ticker: str = "AAA") -> dict[str, Any]:
        response = self.http.get(f"/api/stocks/{ticker}/check")
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def client(world: CheckWorld, monkeypatch: pytest.MonkeyPatch) -> CheckClient:
    return on_a_clock(CheckClient(world), monkeypatch)


def on_a_clock(client: CheckClient, monkeypatch: pytest.MonkeyPatch) -> CheckClient:
    def now() -> datetime:
        return client.now

    monkeypatch.setattr(routes, "utc_now", now)
    return client


def test_a_new_check(world: CheckWorld, client: CheckClient) -> None:
    body = client.check("aaa")
    assert (body["ticker"], body["name"], body["sector"]) == ("AAA", "Alpha", "Tech")
    assert (body["state"], body["message"]) == ("written", None)
    assert (body["origin"], body["origin_text"]) == ("new", ORIGIN_NOTES["new"])
    assert body["checked_at"] == "2024-06-14T22:00:00Z"
    assert body["as_of"] == body["market_date"] == body["backtest_date"] == "2024-06-14"
    assert body["news_text"].endswith("downloaded for this check.")
    assert body["latest_price"] is None
    assert body["notices"] == ["The latest price could not be downloaded. Reason: no quote."]
    assert body["news"] == [
        {
            "id": "N1",
            "published_at": "2024-06-13T12:00:00Z",
            "session": "2024-06-13",
            "headline": "Headline 1",
            "source": "Wire",
            "link": "https://news/1",
        }
    ]
    assert body["news_left_out"] is None

    close = body["close"]
    move = pytest.approx((close - 1) / (close - 2) - 1)
    assert (body["benchmark"], body["following_name"]) == ("SPY", "Next 3 sessions")
    assert body["volume_name"] == "Volume / 20-day mean"
    [reaction] = body["reactions"]
    assert (reaction["session"], reaction["news_count"]) == ("2024-06-13", 1)
    assert reaction["first_day"] == {
        "start": "2024-06-12",
        "end": "2024-06-13",
        "stock": move,
        "benchmark": move,
        "difference": pytest.approx(0),
        "missing": None,
    }
    assert reaction["following"] == {
        "start": "2024-06-13",
        "end": "2024-06-18",
        "stock": None,
        "benchmark": None,
        "difference": None,
        "missing": "not known yet",
    }
    assert (reaction["volume_ratio"], reaction["volume_missing"]) == (pytest.approx(1), None)

    rated = body["rated"]
    names = [(rating["id"], rating["name"]) for rating in rated["ratings"]]
    assert names == [(strategy, info.name) for strategy, info in STRATEGIES.items()]
    for rating in rated["ratings"]:
        assert rating["color"] == rating_color(rating["rating"], world.settings.rating.color)
        assert rating["signs_only"] is False
    assert rated["best_strategy"] in STRATEGIES
    assert rated["quality"]["color"] is not None
    assert rated["quality"]["fetched_at"] is not None
    assert rated["earnings"] == {"date": None, "sessions": None, "soon": False}
    assert (rated["no_quality_reason"], body["not_rated"]) == (None, [])
    assert rated["signals"]

    written = body["written"]
    source = {
        "headline": "Headline 1",
        "source": "Wire",
        "date": "2024-06-13",
        "link": "https://news/1",
    }
    assert written["created_at"] == "2024-06-14T22:00:00Z"
    assert written["what_happened"] == [
        {"title": "Order", "text": "An order was won.", "sources": [source]}
    ]
    assert written["price_reaction"] == [
        {"text": "It coincided with a rise.", "sessions": ["2024-06-13"]}
    ]
    assert written["what_to_watch"] == ["The next report."]
    explanation = written["explanation"]
    assert (explanation["is_sample"], explanation["sample_notice"]) == (False, None)
    assert explanation["outlook"]["base_rate_text"]
    assert explanation["ratings"][0]["adjustment"] == -10


def test_cached_and_unchanged(world: CheckWorld, client: CheckClient) -> None:
    first = client.check()
    client.now += HOUR
    cached = client.check()
    assert (cached["origin"], cached["origin_text"]) == ("cached", ORIGIN_NOTES["cached"])
    assert cached["checked_at"] == first["checked_at"]
    assert client.stored() == {"ticker": "AAA", "check": cached, "empty": None}

    unchanged = client.check(refresh=True)
    assert (unchanged["origin"], unchanged["state"]) == ("unchanged", "written")
    assert unchanged["checked_at"] == "2024-06-14T23:00:00Z"
    assert unchanged["written"] == first["written"]
    assert len(world.model.requests) == 1


def test_the_latest_price(world: CheckWorld, client: CheckClient) -> None:
    client.now = MONDAY_EVENING - 7 * HOUR
    world.with_quotes(AAA=Quote(500.0, client.now))
    body = client.check()
    assert body["latest_price"] == {
        "price": 500.0,
        "time": "2024-06-17T15:00:00Z",
        "change": pytest.approx(500 / body["close"] - 1),
    }


def test_a_sample_has_its_notice_once(world: CheckWorld, monkeypatch: pytest.MonkeyPatch) -> None:
    client = on_a_clock(CheckClient(world, make_explanation_model), monkeypatch)
    response = client.post()
    assert response.text.count(SAMPLE_MARKER) == 1
    written = response.json()["written"]
    assert written["explanation"]["sample_notice"] == SAMPLE_MARKER
    assert written["what_happened"][0]["title"] == "News of the session of 2024-06-13"
    assert written["price_reaction"][0]["text"].startswith("On the day of the news: ")
    assert "The next news about the company." in written["what_to_watch"]


def test_news_that_was_not_used(world: CheckWorld, monkeypatch: pytest.MonkeyPatch) -> None:
    world.settings = tune(world.settings, "check", max_news=1)
    client = on_a_clock(CheckClient(world), monkeypatch)
    world.with_news(AAA=[STORY, story(2, "2024-06-13 13:00"), story(3, "2024-06-13 13:30")])
    body = client.check()
    assert len(body["news"]) == 1
    assert body["news_left_out"] == left_out_text(2)
    assert "2 further items" in body["news_left_out"]
    assert "1 further item of" in left_out_text(1)


def test_unrated(client: CheckClient) -> None:
    body = client.check("DDD")
    assert (body["state"], body["message"]) == ("unrated", UNRATED_TEXT)
    assert (body["rated"], body["written"]) == (None, None)
    assert len(body["not_rated"]) == 1
    assert len(body["news"]) == len(body["reactions"]) == 1
    assert client.stored("DDD")["check"]["state"] == "unrated"


def test_a_stock_outside_the_preset_has_a_history(world: CheckWorld, client: CheckClient) -> None:
    address = "/api/stocks/EXTRA/history"
    assert client.http.get(address).status_code == 404
    # The prepared answer cites a news item that this stock does not have.
    body = client.check("EXTRA")
    assert (body["state"], body["written"]) == ("failed", None)
    assert body["message"].startswith("Nothing could be written: ")
    assert body["reactions"] == body["news"] == []
    history = client.http.get(address).json()
    assert (history["entries"], history["total"]) == ([], 0)
    assert "A check on demand is logged" in history["empty"]

    world.with_news(EXTRA=[STORY])
    assert client.check("EXTRA", refresh=True)["state"] == "written"
    [entry] = client.http.get(address).json()["entries"]
    mark = {"id": "check_on_demand", "name": "From a check on demand", "mark": "CHECK"}
    assert entry["source"] == entry["outlook"]["source"] == mark


def test_failed(world: CheckWorld, client: CheckClient) -> None:
    world.model = FakeModel([ModelRefusalError("declined")])
    body = client.check()
    assert (body["state"], body["written"]) == ("failed", None)
    assert body["message"] == "Nothing could be written: declined."
    assert body["rated"] is not None
    assert client.stored()["check"]["state"] == "failed"


def test_not_written(world: CheckWorld, monkeypatch: pytest.MonkeyPatch) -> None:
    client = on_a_clock(CheckClient(world, lambda _: None), monkeypatch)
    body = client.check()
    assert (body["state"], body["message"]) == ("not_written", SWITCHED_OFF_TEXT)
    assert (body["written"], len(body["reactions"])) == (None, 1)
    # It is not stored.
    assert client.stored() == {
        "ticker": "AAA",
        "check": None,
        "empty": "No check of AAA is stored.",
    }


def test_unknown_ticker(client: CheckClient) -> None:
    response = client.post("nope")
    assert response.status_code == 404
    assert response.json()["detail"].startswith("There are no prices for NOPE.")
    assert client.post("%20").status_code == 404
    assert client.stored("nope")["empty"] == "No check of NOPE is stored."


def test_while_the_pipeline_runs(world: CheckWorld, client: CheckClient) -> None:
    client.check()
    with file_lock(world.settings.storage.lock_dir / PIPELINE_LOCK, shared=True):
        response = client.post(refresh=True)
        assert (response.status_code, response.json()["detail"]) == (409, SCAN_RUNNING_TEXT)
        assert client.stored()["check"]["state"] == "written"


def test_without_a_scan(world: CheckWorld, client: CheckClient) -> None:
    world.settings.storage.app_db.unlink()
    response = client.post()
    assert (response.status_code, response.json()["detail"]) == (409, NO_SCAN_TEXT)


def test_a_check_needs_a_json_body(world: CheckWorld, client: CheckClient) -> None:
    """So that a page of another origin cannot start one."""
    address = "/api/stocks/AAA/check"
    assert client.http.post(address).status_code == 422
    plain = client.http.post(address, content="{}", headers={"content-type": "text/plain"})
    assert plain.status_code == 422
    assert world.model.requests == []


def test_the_source_of_log_entries(world: CheckWorld, client: CheckClient) -> None:
    client.check()
    checked, scanned = client.http.get("/api/stocks/AAA/history").json()["entries"]
    assert (checked["source"]["id"], checked["source"]["mark"]) == ("check_on_demand", "CHECK")
    assert scanned["source"] == {"id": "daily_run", "name": "From a daily run", "mark": None}
    outlooks = client.http.get("/api/history/outlooks").json()["items"]
    marks = [item["source"]["mark"] for item in outlooks if item["ticker"] == "AAA"]
    assert marks == ["CHECK", None]


def test_meta(world: CheckWorld, client: CheckClient) -> None:
    meta = client.http.get("/api/meta").json()
    texts = meta["check"]
    assert (texts["name"], texts["what_to_watch"]) == ("Stock check", "What to watch")
    assert (texts["notes"], texts["quote_note"]) == ([REACTION_NOTE], QUOTE_NOTE)
    assert meta["explanation"]["company_quality"] == "Company quality"
    # The screens show times in the user's time zone, so no sentence may have one of its own.
    assert not any(re.search(r"\d|UTC", note) for note in ORIGIN_NOTES.values())
    assert world.model.requests == []


# The assessment of a stock, which a check can write too


def assessment(client: CheckClient, ticker: str = "AAA") -> dict[str, Any]:
    response = client.http.get(f"/api/stocks/{ticker}/explanation")
    assert response.status_code == 200, response.text
    return response.json()


def test_a_check_replaces_the_daily_explanation(world: CheckWorld, client: CheckClient) -> None:
    before = assessment(client)
    assert (before["source"]["id"], before["as_of"]) == ("daily_run", "2024-06-14")
    assert before["explanation"]["is_sample"] is True

    client.now = MONDAY_EVENING
    written = client.check()["written"]
    after = assessment(client)
    assert after["source"] == {
        "id": "check_on_demand",
        "name": "From a check on demand",
        "mark": "CHECK",
    }
    assert (after["state"], after["message"], after["can_write"]) == ("written", None, True)
    assert (after["scan_date"], after["as_of"]) == ("2024-06-14", "2024-06-17")
    assert after["created_at"] == written["created_at"] == "2024-06-17T22:00:00Z"
    assert after["explanation"] == written["explanation"]
    rows = client.http.get("/api/scan/latest").json()["rows"]
    summaries = {row["ticker"]: row["explanation"] for row in rows}
    assert summaries["AAA"] == {"state": "written", "is_sample": False, "points": -10}
    assert summaries["BBB"]["is_sample"] is True


def test_the_assessment_of_an_excluded_stock(client: CheckClient) -> None:
    client.check("DDD")
    body = assessment(client, "DDD")
    assert (body["state"], body["can_write"]) == ("none", False)
    assert body["source"] is body["as_of"] is body["created_at"] is body["explanation"] is None


def test_a_check_downloads_the_company_profile(client: CheckClient) -> None:
    address = "/api/stocks/extra/company"
    assert client.http.get(address).json()["is_stored"] is False
    client.check("EXTRA")
    assert client.http.get(address).json()["name"] == "Maker Corporation"
