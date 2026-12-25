"""The earlier log entries in the input of an explanation."""

import json
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from stock_scanner.backtest.result import BacktestResult
from stock_scanner.config import Settings
from stock_scanner.explain.inputs import build_input
from stock_scanner.explain.prompt import system_prompt
from stock_scanner.history.recall import past_entries, select_past
from stock_scanner.scan import ScanResult
from stock_scanner.storage.history_store import HistoryStore
from tests.history_helpers import DAY, log_entry, outcome, written

SmallScan = tuple[ScanResult, BacktestResult]


def days_before(count: int) -> date:
    return DAY - timedelta(days=count)


def history_of(small: SmallScan, settings: Settings, store: HistoryStore) -> tuple[list, str]:
    scan, backtest = small
    past = past_entries(store, "AAA", scan.scan_date, settings.history.entries_for_explanation)
    stock = build_input(scan, scan.rows[0], backtest, [], settings, past)
    return json.loads(stock.text)["history"], stock.fingerprint


def test_an_entry_in_the_document(small_scan: SmallScan, settings: Settings) -> None:
    entry = log_entry(day=days_before(30), explanation=written(points=-10), close=123.456)
    known = outcome(day=days_before(30), change=-2.345, target=DAY)
    scan, backtest = small_scan
    past = select_past([entry], [known], DAY, 5)
    [shown] = json.loads(build_input(scan, scan.rows[0], backtest, [], settings, past).text)[
        "history"
    ]
    assert shown == {
        "scan_date": "2024-05-15",
        "close": 123.46,
        "ratings": [
            {"rating": "Short-term", "base": 50.0, "news_adjustment": -10, "final": 40.0},
            {"rating": "Medium-term", "base": 60.0, "news_adjustment": -10, "final": 50.0},
            {"rating": "Long-term", "base": 70.0, "news_adjustment": -10, "final": 60.0},
        ],
        "not_rated_because": [],
        "active_signals": ["T1", "V1"],
        "assessment": {
            "written_by": "m-dated",
            "is_sample": False,
            "news_adjustment": {"points": -10, "reason": "A reason."},
            "outlook": {
                "direction": "above",
                "probability_percent": 65,
                "horizon_sessions": 20,
                "base_rate": {
                    "horizon_sessions": 20,
                    "above_percent": 55.0,
                    "below_percent": 45.0,
                    "cases": 412,
                    "past_days": "Trend + Momentum",
                    "fallback": False,
                },
            },
            "outcome": {"return_percent": -2.35, "direction_came_true": False},
        },
    }


def test_only_earlier_dates_limited_and_newest_first(
    small_scan: SmallScan, settings: Settings, tmp_path: Path
) -> None:
    with closing(HistoryStore(tmp_path / "app.sqlite")) as store:
        assert history_of(small_scan, settings, store)[0] == []
        store.add_entries([log_entry(day=days_before(count)) for count in (3, 9, 1, 7, 5, 11)])
        # Another run of a day: its last entry counts, and it takes no second place.
        store.add_entries([log_entry(day=days_before(1), base=70.0), log_entry("BBB")])
        shown, before = history_of(small_scan, settings, store)
        assert [entry["scan_date"] for entry in shown] == [
            str(days_before(count)) for count in (1, 3, 5, 7, 9)
        ]
        assert shown[0]["ratings"][0]["base"] == 70.0

        # Logging the day itself, or a later one, changes nothing in its document.
        store.add_entries([log_entry(), log_entry(day=DAY + timedelta(days=3))])
        assert history_of(small_scan, settings, store) == (shown, before)


def test_an_entry_that_was_logged_late_stays_in_the_history() -> None:
    late = datetime(2024, 6, 13, 12, tzinfo=UTC)
    entry = log_entry(day=days_before(4), explanation=written(), logged_at=late)
    assert [past.entry for past in select_past([entry], [], DAY, 5)] == [entry]


def test_samples_are_marked(small_scan: SmallScan, settings: Settings, tmp_path: Path) -> None:
    sample = written(provider="sample", model="sample")
    with closing(HistoryStore(tmp_path / "app.sqlite")) as store:
        store.add_entries(
            [
                log_entry(day=days_before(2), explanation=sample),
                log_entry(day=days_before(1), ratings={}, exclusion_reasons=("not_in_scan",)),
            ]
        )
        missing, marked = history_of(small_scan, settings, store)[0]
    assert marked["assessment"]["is_sample"] is True
    assert marked["assessment"]["outcome"] is None
    assert (missing["assessment"], missing["ratings"]) == (None, [])
    assert missing["not_rated_because"] == ["Not among the scanned stocks"]
    assert '"is_sample" is true' in system_prompt(settings)


@pytest.mark.parametrize(
    ("stored", "known"),
    [
        (outcome(day=days_before(30), target=DAY), True),
        (outcome(day=days_before(30), target=DAY + timedelta(days=1)), False),
        (outcome(day=days_before(30), horizon=5, target=days_before(23)), False),
        (outcome(day=days_before(30), change=None, target=DAY), False),
        (outcome(day=days_before(29), target=DAY), False),
    ],
)
def test_an_outcome_is_given_only_if_it_was_known_then(stored: object, known: bool) -> None:
    entry = log_entry(day=days_before(30), explanation=written())
    [past] = select_past([entry], [stored], DAY, 5)
    assert (past.outcome is not None) == known
