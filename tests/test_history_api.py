"""The track record and the history of a stock in the web API, on a small log."""

from contextlib import closing
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stock_scanner.api.app import create_app
from stock_scanner.config import Settings
from stock_scanner.explain.texts import SAMPLE_MARKER
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.texts import NOT_WRITTEN_TEXT
from stock_scanner.pipeline import run_pipeline
from stock_scanner.rating import rating_color
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.track_record.texts import (
    BASE_RATE_ALONE_TEXT,
    FEW_CASES_MARK,
    FIGURE_TEXTS,
    NO_OUTLOOK_TEXT,
    SAMPLE_NOTE,
    TRACK_RECORD_NOTES,
    few_cases_text,
    late_text,
)
from tests.helpers import FakeProvider, scan_bars, tune
from tests.history_helpers import log_entry, outcome, written

NEXT_DAY = date(2024, 6, 17)
LATE = datetime(2024, 6, 20, 12, tzinfo=UTC)
OPUS = "claude-opus-5-6"
SAMPLE = {"provider": "sample", "model": "sample"}


def client_of(settings: Settings, folder: Path) -> TestClient:
    app = create_app(settings, universe_dir=folder, web_dist=folder / "dist")
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture
def client(small: Settings, tmp_path: Path) -> TestClient:
    return client_of(small, tmp_path)


def marked(entry: LogEntry) -> LogEntry:
    """The entry with the marker of a sample in a text, as samples are stored."""
    content = entry.explanation.content
    outlook = content.outlook.model_copy(
        update={"difference_from_base_rate": f"{SAMPLE_MARKER} None."}
    )
    content = content.model_copy(update={"outlook": outlook})
    return replace(entry, explanation=replace(entry.explanation, content=content))


@pytest.fixture
def log(small: Settings) -> None:
    """Ids 1 to 8: true, not true, late, sample, waiting, never known, repeated, untold."""
    with closing(HistoryStore(small.storage.app_db)) as store:
        store.add_entries(
            [
                log_entry("TRUE", explanation=written(80, points=5)),
                log_entry("WRONG", explanation=written(60, "below", 5, model=OPUS)),
                log_entry("LATE", explanation=written(), logged_at=LATE),
                marked(log_entry("SAMPLE", explanation=written(55, **SAMPLE), logged_at=LATE)),
                log_entry("WAIT", NEXT_DAY, written(70)),
                log_entry("NEVER", explanation=written(70, horizon=60)),
                log_entry("TRUE", explanation=written(90, "below", points=-5)),
                log_entry("TRUE", NEXT_DAY, top_group=False),
            ]
        )
        store.add_outcomes(
            [
                outcome("TRUE", change=2.5),
                outcome("TRUE", horizon=5, change=0.0, target=date(2024, 6, 24)),
                outcome("WRONG", horizon=5, change=1.0),
                outcome("LATE", change=4.0),
                outcome("NEVER", horizon=60, change=None),
            ]
        )


@pytest.mark.usefixtures("log")
def test_the_counts(client: TestClient, small: Settings) -> None:
    body = client.get("/api/track-record").json()
    assert body["horizons"] == [
        {"horizon": None, "name": "All horizons"},
        {"horizon": 5, "name": "5 sessions"},
        {"horizon": 20, "name": "20 sessions"},
        {"horizon": 60, "name": "60 sessions"},
    ]
    assert body["outlook_counts"][0] == {
        "horizon": None,
        "logged": 4,
        "scored": 2,
        "waiting": 1,
        "unavailable": 1,
        "next_due": "2024-07-17",
    }
    assert [entry["logged"] for entry in body["outlook_counts"]] == [4, 1, 2, 1]
    # Six stock-days with three horizons each.
    assert body["base_rate_counts"][0]["logged"] == 18
    assert body["late"] == (
        f"Outlooks of AI models logged late and not counted: 1. {late_text(small)}"
    )


@pytest.mark.usefixtures("log")
def test_the_figures(small: Settings, tmp_path: Path) -> None:
    settings = tune(small, "track_record", min_cases=2)
    body = client_of(settings, tmp_path).get("/api/track-record").json()
    assert [(model["id"], model["name"]) for model in body["models"]] == [
        ("all", "All AI models"),
        (f"anthropic/{OPUS}", "Claude Opus 5.6"),
        ("anthropic/m", "m"),
    ]
    everything, opus, _ = [model["comparisons"][0] for model in body["models"]]
    figures, rate = everything["model"], everything["base_rate"]
    assert (figures["cases"], figures["true_share"], figures["enough_cases"]) == (2, 0.5, True)
    assert figures["mean_probability"] == pytest.approx(0.7)
    assert figures["brier_score"] == pytest.approx((0.04 + 0.36) / 2)
    assert (rate["cases"], rate["true_share"]) == (2, 1.0)
    assert rate["mean_probability"] == pytest.approx(0.55)
    assert figures["bands"][3] == {
        "name": "80 to under 90%",
        "lower": 80,
        "upper": 90,
        "cases": 1,
        "true_share": 1.0,
        "enough_cases": False,
    }
    assert everything["missing"] is None
    assert (opus["model"]["cases"], opus["model"]["true_share"]) == (1, 0.0)
    assert not opus["model"]["enough_cases"]

    # Of the first and of the third; the zero return over five sessions was no gain.
    alone = body["base_rate_alone"]
    assert [entry["horizon"] for entry in alone] == [None, 5, 20, 60]
    assert [entry["figures"]["cases"] for entry in alone] == [4, 2, 2, 0]
    assert alone[1]["figures"]["true_share"] == 0.5


@pytest.mark.usefixtures("log")
def test_the_news_adjustment(client: TestClient) -> None:
    adjustment = client.get("/api/track-record").json()["adjustment"]
    assert (adjustment["horizon_name"], adjustment["missing"]) == ("20 sessions", None)
    assert adjustment["groups"] == [
        {
            "name": name,
            "cases": cases,
            "mean_return": mean,
            "gain_share": share,
            "enough_cases": False,
        }
        for name, cases, mean, share in (
            ("Below zero", 0, None, None),
            ("Zero", 0, None, None),
            ("Above zero", 1, 0.025, 1.0),
        )
    ]
    assert [(entry["id"], entry["name"]) for entry in adjustment["correlations"]] == [
        ("short_term", "Short-term"),
        ("medium_term", "Medium-term"),
        ("long_term", "Long-term"),
    ]
    assert adjustment["correlations"][0]["base"] is None
    assert "+1 means that higher ratings always did better" in adjustment["correlation_text"]


@pytest.mark.usefixtures("log")
def test_what_is_missing(client: TestClient) -> None:
    body = client.get("/api/track-record").json()
    all_models, opus, _ = body["models"]
    assert [entry["missing"] is None for entry in all_models["comparisons"]] == [
        True,
        True,
        True,
        False,
    ]
    assert all_models["comparisons"][3]["missing"] == {
        "text": "Logged outlooks of AI models over 60 sessions: 1. There are no prices to score "
        "them.",
        "due_text": None,
        "due": None,
    }
    assert opus["comparisons"][2]["missing"]["text"] == (
        "No outlooks of Claude Opus 5.6 over 20 sessions are logged yet. The first result can "
        "appear 20 sessions after the scan date of the first one."
    )
    assert body["base_rate_alone"][3]["missing"] == {
        "text": "Logged base rates over 60 sessions: 6. No outcome is known yet.",
        "due_text": "The first result can appear with a scan run after the close of",
        "due": "2024-09-11",
    }


def test_the_texts(client: TestClient, small: Settings) -> None:
    body = client.get("/api/track-record").json()
    assert body["notes"] == TRACK_RECORD_NOTES
    assert {entry["id"]: (entry["name"], entry["description"]) for entry in body["figures"]} == (
        FIGURE_TEXTS
    )
    texts = body["texts"]
    assert texts["base_rate_alone"]["description"] == BASE_RATE_ALONE_TEXT
    assert texts["too_few_cases"] == {
        "name": FEW_CASES_MARK,
        "description": few_cases_text(small.track_record.min_cases),
    }
    assert all(text for text in texts.values())


def test_an_empty_log(client: TestClient) -> None:
    body = client.get("/api/track-record").json()
    assert [model["id"] for model in body["models"]] == ["all"]
    assert body["late"] is None
    first_result = "yet. The first result can appear 5 sessions after the scan date of the first"
    for missing in (
        body["models"][0]["comparisons"][0]["missing"],
        body["base_rate_alone"][0]["missing"],
    ):
        assert first_result in missing["text"]
        assert missing["due"] is None
    assert body["adjustment"]["missing"]["text"].startswith("No news adjustments by AI models")
    outlooks = client.get("/api/history/outlooks").json()
    assert outlooks == {"total": 0, "items": [], "empty": NO_OUTLOOK_TEXT}


@pytest.mark.usefixtures("log")
def test_the_logged_outlooks(client: TestClient, small: Settings) -> None:
    body = client.get("/api/history/outlooks").json()
    assert (body["total"], body["empty"]) == (7, None)
    rows = {row["id"]: row for row in body["items"]}
    # The newest scan date first, then the one logged last.
    assert list(rows) == [5, 7, 6, 4, 3, 2, 1]

    assert [
        (
            rows[number]["ticker"],
            rows[number]["state"],
            rows[number]["price_return"],
            rows[number]["not_counted"] and rows[number]["not_counted"]["reason"],
        )
        for number in range(1, 8)
    ] == [
        ("TRUE", "came_true", 0.025, None),
        ("WRONG", "not_true", 0.01, None),
        ("LATE", "came_true", 0.04, "late"),
        ("SAMPLE", "waiting", None, "sample"),
        ("WAIT", "waiting", None, None),
        ("NEVER", "unavailable", None, None),
        ("TRUE", "not_true", 0.025, "repeated"),
    ]
    assert [rows[number]["result"] for number in (1, 2, 5)] == [
        "came true",
        "did not come true",
        "not known yet",
    ]
    assert rows[6]["result"].startswith("will stay unknown, the prices end before that day")

    first = rows[2]
    assert (first["scan_date"], first["name"]) == ("2024-06-14", "WRONG Inc.")
    assert first["logged_at"] == "2024-06-14T22:00:00Z"
    # The fifth session after that Friday; the exchange was closed on Wednesday.
    assert first["decided_on"] == "2024-06-24"
    assert first["model"] == "Claude Opus 5.6"
    outlook = first["outlook"]
    assert outlook["sentence"] == "60% that the close 5 sessions later is below that day's close."
    assert (outlook["direction"], outlook["probability_percent"]) == ("below", 60)
    assert (outlook["base_rate"]["percent"], outlook["base_rate"]["cases"]) == (45.0, 412)
    assert rows[3]["not_counted"] == {
        "reason": "late",
        "mark": "LOGGED LATE",
        "text": late_text(small),
    }


@pytest.mark.usefixtures("log")
def test_a_sample_among_the_outlooks(client: TestClient) -> None:
    response = client.get("/api/history/outlooks")
    [sample] = [row for row in response.json()["items"] if row["is_sample"]]
    assert sample["model"] is None
    assert sample["not_counted"] == {"reason": "sample", "mark": "SAMPLE", "text": SAMPLE_NOTE}
    # Whoever shows a sample marks it, so its texts come without the marker.
    assert sample["outlook"]["difference_from_base_rate"] == "None."
    assert SAMPLE_MARKER not in response.text


@pytest.mark.usefixtures("log")
def test_the_number_of_outlooks(small: Settings, tmp_path: Path) -> None:
    client = client_of(tune(small, "app.history", outlooks=2, max_items=3), tmp_path)

    def shown(query: str = "") -> tuple[int, list[int]]:
        body = client.get(f"/api/history/outlooks{query}").json()
        return body["total"], [row["id"] for row in body["items"]]

    assert shown() == (7, [5, 7])
    assert shown("?limit=3") == (7, [5, 7, 6])
    for limit in ("0", "4", "x"):
        assert client.get(f"/api/history/outlooks?limit={limit}").status_code == 422


@pytest.mark.usefixtures("log")
def test_the_history_of_a_stock(client: TestClient, small: Settings) -> None:
    body = client.get("/api/stocks/true/history").json()
    assert (body["ticker"], body["total"], body["empty"]) == ("TRUE", 3, None)
    untold, repeated, first = body["entries"]
    assert [entry["id"] for entry in body["entries"]] == [8, 7, 1]

    assert (untold["scan_date"], untold["group"]) == ("2024-06-17", "tracked")
    assert (untold["outlook"], untold["no_outlook"]) == (None, NOT_WRITTEN_TEXT)
    assert untold["adjustment"] is None
    assert [later["is_waiting"] for later in untold["outcomes"]] == [True] * 3

    assert (first["group"], first["close"], first["adjustment"]) == ("top stock", 100.0, 5)
    assert first["ratings"][0] == {
        "id": "short_term",
        "name": "Short-term",
        "base": 50.0,
        "final": 55.0,
        "color": rating_color(55.0, small.rating.color),
    }
    assert [rating["final"] for rating in first["ratings"]] == [55.0, 65.0, 75.0]
    assert first["best_strategy"] == "long_term"
    assert (first["signals"], first["not_rated"], first["signs_only"]) == (["T1", "V1"], [], False)
    assert (first["outlook"]["state"], first["outlook"]["not_counted"]) == ("came_true", None)
    assert repeated["outlook"]["not_counted"]["mark"] == "REPEATED"
    assert first["outcomes"] == [
        {
            "horizon": 5,
            "decided_on": "2024-06-24",
            "is_waiting": False,
            "price_return": 0.0,
            "text": None,
        },
        {
            "horizon": 20,
            "decided_on": "2024-07-16",
            "is_waiting": False,
            "price_return": 0.025,
            "text": None,
        },
        {
            "horizon": 60,
            "decided_on": "2024-09-11",
            "is_waiting": True,
            "price_return": None,
            "text": "not known yet",
        },
    ]

    never = client.get("/api/stocks/NEVER/history").json()["entries"][0]["outcomes"][2]
    assert (never["is_waiting"], never["price_return"]) == (False, None)
    assert never["text"].startswith("will stay unknown")
    assert len(client.get("/api/stocks/TRUE/history?limit=1").json()["entries"]) == 1


def test_an_entry_without_a_rating(client: TestClient, small: Settings) -> None:
    entry = log_entry(
        ratings={}, exclusion_reasons=("not_in_scan",), close=None, quality=None, signals=()
    )
    with closing(HistoryStore(small.storage.app_db)) as store:
        store.add_entries([entry, log_entry("BBB", quality=None)])
    [sent] = client.get("/api/stocks/AAA/history").json()["entries"]
    assert (sent["ratings"], sent["close"], sent["no_outlook"]) == ([], None, None)
    assert sent["not_rated"] == ["Not among the scanned stocks"]
    assert not sent["signs_only"]
    assert client.get("/api/stocks/BBB/history").json()["entries"][0]["signs_only"]


def test_stocks_without_an_entry(client: TestClient, small: Settings, tmp_path: Path) -> None:
    response = client.get("/api/stocks/DDD/history")
    assert response.status_code == 404
    assert "DDD is neither in the latest scan nor in the log" in response.json()["detail"]
    run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    # In the scan, but excluded, so it is not logged.
    body = client.get("/api/stocks/DDD/history").json()
    assert (body["total"], body["entries"]) == (0, [])
    assert "the top 20 stocks of each strategy" in body["empty"]
    assert "for 60 sessions" in body["empty"]
    assert client.get("/api/stocks/NOPE/history").status_code == 404


@pytest.mark.usefixtures("log")
def test_reading_changes_nothing(client: TestClient, small: Settings) -> None:
    def stored() -> list[object]:
        with closing(HistoryStore(small.storage.app_db)) as store:
            return [store.entry_count(), *map(asdict, store.outcomes())]

    before = stored()
    for path in ("track-record", "history/outlooks", "stocks/TRUE/history"):
        assert client.get(f"/api/{path}").status_code == 200
        assert client.post(f"/api/{path}").status_code == 405
    assert stored() == before
