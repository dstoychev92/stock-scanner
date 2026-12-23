"""The storage of the written explanations."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from stock_scanner.backtest.result import BacktestResult
from stock_scanner.config import Settings
from stock_scanner.explain.checks import checked_explanation
from stock_scanner.explain.inputs import build_input
from stock_scanner.explain.provider import Usage
from stock_scanner.scan import ScanResult
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.explanation_store import (
    ExplanationKey,
    ExplanationRecord,
    ExplanationStore,
)
from stock_scanner.storage.sqlite import open_database
from tests.company_helpers import news_item
from tests.explain_helpers import GOOD_ANSWER

DAY = date(2024, 6, 14)
KEY = ExplanationKey("AAA", DAY, "anthropic", "m", "medium", "1", "print")
MORNING = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)


@pytest.fixture
def explanations(tmp_path: Path) -> Iterator[ExplanationStore]:
    store = ExplanationStore(tmp_path / "app.sqlite")
    yield store
    store.close()


@pytest.fixture
def record(small_scan: tuple[ScanResult, BacktestResult], settings: Settings) -> ExplanationRecord:
    scan, backtest = small_scan
    stock = build_input(scan, scan.rows[0], backtest, [news_item(1)], settings)
    return ExplanationRecord(
        key=KEY,
        created_at=MORNING,
        answered_by="m-dated",
        input_document=stock.text,
        explanation=checked_explanation(GOOD_ANSWER, stock, settings),
        failure=None,
        attempts=1,
        usage=Usage(1000, 200),
        cost_usd=0.25,
    )


def failed(record: ExplanationRecord, **changes: object) -> ExplanationRecord:
    return replace(record, explanation=None, failure="refused", **changes)


def test_round_trip_and_nothing_is_replaced(
    explanations: ExplanationStore, record: ExplanationRecord, tmp_path: Path
) -> None:
    explanations.add(record)
    assert explanations.newest_explanation("AAA", DAY) == record
    newer = replace(record, created_at=MORNING.replace(hour=9), attempts=2)
    explanations.add(newer)
    assert explanations.newest_explanation("AAA", DAY) == newer
    with sqlite3.connect(tmp_path / "app.sqlite") as connection:
        rows = connection.execute("SELECT id, attempts FROM explanations").fetchall()
    assert rows == [(1, 1), (2, 2)]


def test_newest_record_includes_failures(
    explanations: ExplanationStore, record: ExplanationRecord
) -> None:
    assert explanations.newest_record("AAA", DAY) is None
    explanations.add(record)
    failure = failed(record)
    explanations.add(failure)
    assert explanations.newest_record("AAA", DAY) == failure
    assert explanations.newest_explanation("AAA", DAY) == record
    assert explanations.newest_explanation("AAA", date(2024, 6, 13)) is None
    assert explanations.newest_explanation("BBB", DAY) is None


@pytest.mark.parametrize(
    "change",
    [
        {"ticker": "BBB"},
        {"scan_date": date(2024, 6, 13)},
        {"provider": "sample"},
        {"model": "other"},
        {"effort": "high"},
        {"prompt_version": "2"},
        {"fingerprint": "other"},
    ],
)
def test_only_the_same_key_is_reused(
    explanations: ExplanationStore, record: ExplanationRecord, change: dict[str, object]
) -> None:
    explanations.add(failed(record))
    assert explanations.reusable(KEY) is None
    explanations.add(record)
    assert explanations.reusable(KEY) == record
    assert explanations.reusable(replace(KEY, **change)) is None


def test_cost_per_day_in_utc(explanations: ExplanationStore, record: ExplanationRecord) -> None:
    today, before = date(2026, 12, 23), date(2026, 12, 22)
    assert explanations.cost_of_day(today) == 0
    explanations.add(record)
    explanations.add(failed(record, created_at=datetime(2026, 12, 23, 23, 59, 59, tzinfo=UTC)))
    explanations.add(replace(record, created_at=datetime(2026, 12, 22, 23, 59, 59, tzinfo=UTC)))
    assert explanations.cost_of_day(today) == pytest.approx(0.5)
    first, second = explanations.day_totals()
    assert (first.day, first.written, first.failed) == (today, 1, 1)
    assert (first.usage, first.cost_usd) == (Usage(2000, 400), pytest.approx(0.5))
    assert (second.day, second.written, second.failed) == (before, 1, 0)


def test_a_record_has_an_explanation_or_a_failure(
    explanations: ExplanationStore, record: ExplanationRecord
) -> None:
    for wrong in (replace(record, failure="x"), replace(record, explanation=None)):
        with pytest.raises(sqlite3.IntegrityError):
            explanations.add(wrong)


def test_a_database_of_version_6_keeps_its_rows(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    old = open_database(path, app_store._MIGRATIONS[:6])
    old.execute(
        "INSERT INTO backtest_runs VALUES"
        " (1, '2024-06-14', '2024-06-15T08:00:00+00:00', 'small', '[5]', 10, 30, 50.0, 'SPY')"
    )
    old.commit()
    assert old.execute("PRAGMA user_version").fetchone()[0] == 6
    old.close()
    store = ExplanationStore(path)
    assert store.day_totals() == []
    store.close()
    backtests = AppStore(path)
    result = backtests.latest_backtest()
    backtests.close()
    assert result is not None
    assert result.preset == "small"
