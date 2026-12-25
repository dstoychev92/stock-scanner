"""The written explanations in the web API, without network or AI model."""

from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stock_scanner.api.app import create_app
from stock_scanner.config import Settings
from stock_scanner.explain.explanation import Explanation, NewsSource
from stock_scanner.explain.provider import ModelRefusalError
from stock_scanner.explain.report import ExplainReport
from stock_scanner.explain.selection import SelectedModel, make_explanation_model
from stock_scanner.explain.texts import (
    BASE_RATE_NOTE,
    SAMPLE_MARKER,
    SWITCHED_OFF_TEXT,
    explain_summary,
)
from stock_scanner.invalidation import invalidation_level
from stock_scanner.pipeline import run_pipeline
from stock_scanner.rating import rating_color
from stock_scanner.scan import ScanResult
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import ExplanationRecord, ExplanationStore
from stock_scanner.strategies import rating_name
from stock_scanner.texts import NO_LEVEL_TEXT, NO_SCAN_TEXT
from tests.company_helpers import NOW, news_item
from tests.explain_helpers import FakeModel
from tests.helpers import FRIDAY, FakeProvider, scan_bars, tune

MODEL = "claude-sonnet-5-6"
MORNING = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)

ClientFactory = Callable[[Settings], TestClient]


@pytest.fixture
def client_for(tmp_path: Path) -> ClientFactory:
    def make(settings: Settings) -> TestClient:
        app = create_app(
            settings,
            make_provider=lambda _: FakeProvider(scan_bars()),
            universe_dir=tmp_path,
            web_dist=tmp_path / "dist",
        )
        return TestClient(app, base_url="http://127.0.0.1")

    return make


@pytest.fixture
def scan(small: Settings, tmp_path: Path) -> ScanResult:
    """A stored scan with news for every stock and without explanations."""
    with closing(CompanyStore(small.storage.app_db)) as companies:
        for ticker in ("AAA", "BBB", "CCC"):
            companies.add_news(ticker, [news_item(1)], NOW)
    return run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path).scan


def write(settings: Settings, folder: Path, model: FakeModel | None) -> None:
    """Run the pipeline once more, with a fake AI model or with samples."""
    prices = settings.explain.models[MODEL]
    run_pipeline(
        settings,
        FakeProvider(scan_bars()),
        directory=folder,
        explain=make_explanation_model
        if model is None
        else lambda _: SelectedModel("anthropic", MODEL, "medium", prices, model),
        now=lambda: MORNING,
    )


def record_of(settings: Settings, ticker: str = "AAA") -> ExplanationRecord:
    with closing(ExplanationStore(settings.storage.app_db)) as store:
        record = store.newest_explanation(ticker, FRIDAY)
    assert record is not None
    return record


def add(settings: Settings, record: ExplanationRecord) -> None:
    with closing(ExplanationStore(settings.storage.app_db)) as store:
        store.add(record)


@pytest.mark.usefixtures("scan")
def test_an_explanation_of_the_model(
    client_for: ClientFactory, small: Settings, tmp_path: Path
) -> None:
    write(small, tmp_path, FakeModel())
    record = record_of(small)
    assert record.explanation is not None
    level = record.explanation.invalidation.model_copy(
        update={"price": 1234.565, "name": "Swing low"}
    )
    stored = record.explanation.model_copy(update={"invalidation": level})
    add(small, replace(record, explanation=stored))
    body = client_for(small).get("/api/stocks/aaa/explanation").json()
    assert (body["ticker"], body["scan_date"], body["state"]) == ("AAA", "2024-06-14", "written")
    assert (body["message"], body["created_at"]) == (None, "2026-12-23T08:00:00Z")
    sent = body["explanation"]
    assert (sent["provider"], sent["model"], sent["answered_by"]) == (
        "anthropic",
        "Claude Sonnet 5.6",
        "fake-1-dated",
    )
    assert sent["written_by"] == "Written by Claude Sonnet 5.6"
    assert (sent["is_sample"], sent["sample_notice"]) == (False, None)
    assert (sent["why_now"], sent["company_quality"]) == ("It trends up.", "Sound figures.")
    assert sent["what_to_expect"] == "Past cases did about as well as the baseline."
    assert sent["risks"] == ["The market may fall."]

    outlook = sent["outlook"]
    assert outlook["sentence"] == "55% that the close in 20 sessions is above today's close."
    assert (outlook["direction"], outlook["probability_percent"]) == ("above", 55)
    assert outlook["base_rate"] == {
        "percent": 33.3,
        "cases": 93,
        "past_days": "Baseline (all rated stocks)",
        "fallback": True,
    }
    assert outlook["base_rate_text"].startswith("33.3% of 93 cases, from all stock-days")
    assert outlook["difference_from_base_rate"] == "No reason to differ."

    assert sent["invalidation"] == {
        "text": "Below the level the trend is broken.",
        "sentence": "The setup fails on a close below 1,234.57 (Swing low).",
        "level": {"price": 1234.565, "name": "Swing low"},
    }
    source = {
        "headline": "Headline 1",
        "source": "Wire",
        "date": news_item(1).published_at.date().isoformat(),
        "link": "https://news/1",
    }
    assert sent["news"] == {
        "relevant": True,
        "summary": "One order was won.",
        "claims": [{"text": "An order was won.", "sources": [source]}],
    }
    assert sent["news_adjustment"] == {
        "points": -10,
        "reason": "The order is small.",
        "source": source,
    }
    for found, (strategy, rating) in zip(sent["ratings"], stored.ratings.items(), strict=True):
        assert rating.adjustment == -10
        assert found == {
            "id": strategy,
            "name": rating_name(strategy),
            "base": rating.base,
            "adjustment": -10,
            "final": rating.final,
            "color": rating_color(rating.final, small.rating.color),
        }


@pytest.mark.usefixtures("scan")
def test_a_model_that_left_the_settings_has_its_id_as_name(
    client_for: ClientFactory, small: Settings, tmp_path: Path
) -> None:
    write(small, tmp_path, FakeModel())
    record = record_of(small)
    add(small, replace(record, key=replace(record.key, model="old-model")))
    sent = client_for(small).get("/api/stocks/AAA/explanation").json()["explanation"]
    assert (sent["model"], sent["written_by"]) == ("old-model", "Written by old-model")


@pytest.mark.usefixtures("scan")
def test_a_sample_has_its_notice_once(
    client_for: ClientFactory, small: Settings, tmp_path: Path
) -> None:
    write(small, tmp_path, None)
    response = client_for(small).get("/api/stocks/AAA/explanation")
    sent = response.json()["explanation"]
    assert (sent["is_sample"], sent["sample_notice"]) == (True, SAMPLE_MARKER)
    assert (sent["model"], sent["written_by"]) == (None, "Sample written by code")
    assert response.text.count(SAMPLE_MARKER) == 1
    assert sent["why_now"].startswith("Active signals: ")
    # What is stored keeps the marker in every text.
    stored = record_of(small).explanation
    assert stored is not None
    assert stored.why_now == f"{SAMPLE_MARKER} {sent['why_now']}"


@pytest.mark.usefixtures("scan")
def test_missing_parts_are_null(client_for: ClientFactory, small: Settings, tmp_path: Path) -> None:
    write(small, tmp_path, FakeModel())
    record = record_of(small)
    assert record.explanation is not None
    document = record.explanation.model_dump()
    document["outlook"]["base_rate"] = None
    document["invalidation"].update(price=None, name=None)
    document["news"].update(relevant=False, claims=[])
    add(small, replace(record, explanation=Explanation.model_validate(document)))
    sent = client_for(small).get("/api/stocks/AAA/explanation").json()["explanation"]
    assert sent["outlook"]["base_rate"] is None
    assert sent["outlook"]["base_rate_text"] == "unknown, the backtest has too few cases."
    assert sent["invalidation"]["level"] is sent["invalidation"]["sentence"] is None
    assert sent["news"]["claims"] == []


@pytest.mark.usefixtures("scan")
def test_a_failure(client_for: ClientFactory, small: Settings, tmp_path: Path) -> None:
    write(small, tmp_path, FakeModel([ModelRefusalError("declined.")] * 3))
    client = client_for(small)
    assert client.get("/api/stocks/AAA/explanation").json() == {
        "ticker": "AAA",
        "scan_date": "2024-06-14",
        "state": "failed",
        "message": "No explanation could be written: declined.",
        "source": {"id": "daily_run", "name": "From a daily run", "mark": None},
        "as_of": "2024-06-14",
        "created_at": "2026-12-23T08:00:00Z",
        "can_write": True,
        "explanation": None,
    }
    write(small, tmp_path, FakeModel())
    record = record_of(small)
    later = record.created_at + timedelta(hours=1)
    add(small, replace(record, explanation=None, failure="refused", created_at=later))
    # An explanation counts more than a later failure.
    assert client.get("/api/stocks/AAA/explanation").json()["state"] == "written"


@pytest.mark.usefixtures("scan")
def test_no_explanation(client_for: ClientFactory, small: Settings) -> None:
    client = client_for(small)
    # DDD is in the scan, but excluded.
    for ticker in ("AAA", "DDD"):
        body = client.get(f"/api/stocks/{ticker}/explanation").json()
        assert (body["state"], body["created_at"], body["explanation"]) == ("none", None, None)
        assert "only for the top 20 stocks of each strategy" in body["message"]
        assert body["source"] is body["as_of"] is None
        # A check asks no model about a stock without a rating.
        assert body["can_write"] is (ticker == "AAA")
    off = client_for(tune(small, "explain", provider="off"))
    body = off.get("/api/stocks/AAA/explanation").json()
    assert (body["message"], body["can_write"]) == (SWITCHED_OFF_TEXT, False)


def test_not_found(client_for: ClientFactory, small: Settings, tmp_path: Path) -> None:
    client = client_for(small)
    response = client.get("/api/stocks/AAA/explanation")
    assert (response.status_code, response.json()["detail"]) == (404, NO_SCAN_TEXT)
    run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    for address, detail in (
        ("NOPE/explanation", "NOPE is not in the scan of 2024-06-14."),
        ("AAA/explanation?scan_date=2024-06-13", "No scan is stored for 2024-06-13."),
    ):
        response = client.get(f"/api/stocks/{address}")
        assert (response.status_code, response.json()["detail"]) == (404, detail)
    assert client.get("/api/stocks/AAA/explanation?scan_date=x").status_code == 422


def test_the_date_chooses_the_explanation(
    client_for: ClientFactory, small: Settings, scan: ScanResult, tmp_path: Path
) -> None:
    write(small, tmp_path, FakeModel())
    before = FRIDAY - timedelta(days=1)
    with closing(AppStore(small.storage.app_db)) as store:
        store.save_scan(replace(scan, scan_date=before))
    client = client_for(small)
    # The scan stored last is that of the day before.
    assert client.get("/api/stocks/AAA/explanation").json()["state"] == "none"
    dated = client.get("/api/stocks/AAA/explanation?scan_date=2024-06-14").json()
    assert dated["state"] == "written"
    assert client.get("/api/scan/latest").json()["rows"][0]["explanation"] is None


@pytest.mark.usefixtures("scan")
def test_explanations_in_the_scan(
    client_for: ClientFactory, small: Settings, tmp_path: Path
) -> None:
    client = client_for(small)
    for row in client.get("/api/scan/latest").json()["rows"]:
        assert row["explanation"] is None

    write(small, tmp_path, FakeModel([ModelRefusalError("declined")]))
    first, *others = client.get("/api/scan/latest").json()["rows"]
    assert first["explanation"] == {"state": "failed", "is_sample": False, "points": None}
    for row in others:
        assert row["explanation"] == {"state": "written", "is_sample": False, "points": -10}

    write(small, tmp_path, None)
    for row in client.get("/api/scan/by-date/2024-06-14").json()["rows"]:
        assert row["explanation"] == {"state": "written", "is_sample": True, "points": 0}


def test_invalidation_levels_in_the_scan(
    client_for: ClientFactory, small: Settings, scan: ScanResult
) -> None:
    first, *others = scan.rows
    supported = replace(first, details={**first.details, "low_since_swing_low": first.close - 1})
    without = [replace(row, details=dict.fromkeys(row.details)) for row in others]
    with closing(AppStore(small.storage.app_db)) as store:
        store.save_scan(replace(scan, rows=[supported, *without]))
    sent = client_for(small).get("/api/scan/latest").json()["rows"]
    level = invalidation_level(supported.close, supported.signals, supported.details, small.signals)
    assert level is not None
    assert sent[0]["invalidation"] == {"price": level.price, "name": level.name}
    assert [row["invalidation"] for row in sent[1:]] == [None] * len(others)


@pytest.mark.usefixtures("scan")
def test_one_query_for_all_rows(
    client_for: ClientFactory, small: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(small, tmp_path, None)
    statements: list[str] = []
    opened = ExplanationStore.__init__

    def traced(self: ExplanationStore, path: Path) -> None:
        opened(self, path)
        self._connection.set_trace_callback(statements.append)

    monkeypatch.setattr(ExplanationStore, "__init__", traced)
    rows = client_for(small).get("/api/scan/latest").json()["rows"]
    assert all(row["explanation"] for row in rows)
    assert len(statements) == 1
    assert "FROM explanations" in statements[0]


def test_summaries_prefer_an_explanation_to_a_later_failure(
    small: Settings, scan: ScanResult, tmp_path: Path
) -> None:
    assert scan.rows
    write(small, tmp_path, FakeModel())
    record = record_of(small)
    add(small, replace(record, explanation=None, failure="refused"))
    with closing(ExplanationStore(small.storage.app_db)) as store:
        summaries = store.summaries(FRIDAY)
        assert store.summaries(FRIDAY - timedelta(days=1)) == {}
    assert summaries.keys() == {"AAA", "BBB", "CCC"}
    assert (summaries["AAA"].state, summaries["AAA"].points) == ("written", -10)


def test_the_status_tells_about_the_explanations(
    client_for: ClientFactory, small: Settings
) -> None:
    client = client_for(small)
    assert client.get("/api/scan/status").json()["explanations"] is None
    client.post("/api/scan/run", json={"update_prices": True})
    client.app.state.job.wait(60)
    status = client.get("/api/scan/status").json()
    assert status["state"] == "succeeded"
    assert status["explanations"] == (
        "Sample explanations: 3 written. Samples are written by code and cost nothing."
    )


def test_summary_of_a_run() -> None:
    report = ExplainReport(
        ["A", "B", "C", "D", "E"],
        written=["A", "B"],
        reused=["C"],
        failed={"D": "x"},
        not_attempted=["E"],
        cost_usd=0.08415,
    )
    assert explain_summary(report) == (
        "Explanations: 2 written, 1 stored already, 1 failed, 1 not attempted. "
        "This run cost 0.0842 USD."
    )
    assert explain_summary(ExplainReport([])) == (
        "Explanations: none written. This run cost 0.0000 USD."
    )


def test_meta(client_for: ClientFactory, small: Settings) -> None:
    meta = client_for(small).get("/api/meta").json()
    assert meta["invalidation"]["name"] == "Invalidation level"
    assert meta["invalidation"]["none"] == NO_LEVEL_TEXT
    explanation = meta["explanation"]
    assert explanation["sample_notice"] == SAMPLE_MARKER
    assert (explanation["why"], explanation["outlook"]) == ("Why this rating", "Outlook")
    assert explanation["base_rate"] == {"name": "Base rate", "description": BASE_RATE_NOTE}
    assert "from -15 to +15" in explanation["news_adjustment"]["description"]
    assert explanation["flag"]["id"] != explanation["sample_flag"]["id"]


def test_a_source_without_a_web_address(
    client_for: ClientFactory, small: Settings, scan: ScanResult, tmp_path: Path
) -> None:
    assert scan.rows
    write(small, tmp_path, FakeModel())
    record = record_of(small)
    assert record.explanation is not None
    source = NewsSource(id="N1", headline="H", source="S", date=FRIDAY, link=None)
    adjustment = record.explanation.news_adjustment.model_copy(update={"source": source})
    changed = record.explanation.model_copy(update={"news_adjustment": adjustment})
    add(small, replace(record, explanation=changed))
    sent = client_for(small).get("/api/stocks/AAA/explanation").json()["explanation"]
    assert sent["news_adjustment"]["source"] == {
        "headline": "H",
        "source": "S",
        "date": "2024-06-14",
        "link": None,
    }
