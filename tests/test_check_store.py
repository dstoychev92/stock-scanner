"""The storage of checks: complete, and closed to every change."""

import json
import sqlite3
from contextlib import closing

import pytest

from stock_scanner.check.result import StockCheck
from stock_scanner.locks import LockHeldError, file_lock
from stock_scanner.storage.check_store import CheckStore
from stock_scanner.strategies import rating_name
from tests.check_helpers import CheckWorld


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE checks SET answer = NULL",
        "UPDATE checks SET cost_usd = 0 WHERE id = 1",
        "DELETE FROM checks",
        "INSERT OR REPLACE INTO checks SELECT * FROM checks",
    ],
)
def test_the_database_refuses_every_change(world: CheckWorld, statement: str) -> None:
    world.check()
    with closing(sqlite3.connect(world.settings.storage.app_db)) as connection:
        before = connection.execute("SELECT * FROM checks").fetchall()
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(statement)
        connection.commit()
        assert connection.execute("SELECT * FROM checks").fetchall() == before


def test_round_trip_and_costs(world: CheckWorld) -> None:
    world.costs = True
    result = world.check()
    unrated = world.check("DDD")
    with closing(CheckStore(world.settings.storage.app_db)) as store:
        record = store.newest_check("AAA")
        assert record is not None
        assert (record.id, record.check, record.answer) == (1, result.check, result.answer)
        assert record.key is not None
        assert store.reusable(record.key) == record
        assert record.input_document == world.model.requests[0].document
        without_key = store.newest_check("DDD")
        assert without_key is not None
        assert (without_key.key, without_key.check) == (None, unrated.check)
        # Only what was asked of a model counts.
        [total] = store.day_totals()
        assert (total.written, total.failed, total.cost_usd) == (1, 0, pytest.approx(0.5))
        assert store.newest_check("ZZZ") is None


def test_locks(world: CheckWorld) -> None:
    path = world.settings.storage.lock_dir / "a.lock"

    def is_free(*, shared: bool) -> bool:
        try:
            with file_lock(path, shared=shared, wait=False):
                return True
        except LockHeldError:
            return False

    with file_lock(path, shared=True):
        assert (is_free(shared=True), is_free(shared=False)) == (True, False)
    with file_lock(path):
        assert (is_free(shared=True), is_free(shared=False)) == (False, False)
    assert is_free(shared=False)


def test_a_check_from_before_the_strategies_stays_readable(world: CheckWorld) -> None:
    check = world.check().check
    stored = json.loads(check.model_dump_json())
    old = {"timing": 40.0, "buy": 46.0, "timing_only": False}
    stored["rated"]["ratings"] = {"all_groups": old, "best_entry": {**old, "buy": 52.0}}
    stored["rated"]["timing_only_reason"] = stored["rated"].pop("no_quality_reason")
    del stored["rated"]["best_strategy"]
    rated = StockCheck.model_validate(stored).rated
    assert rated is not None
    assert {name: (entry.signs, entry.rating) for name, entry in rated.ratings.items()} == {
        "all_groups": (40.0, 46.0),
        "best_entry": (40.0, 52.0),
    }
    assert (rated.best_strategy, rated.no_quality_reason) == (None, None)
    assert [rating_name(name) for name in rated.ratings] == [
        "All groups (retired on 2026-12-25)",
        "Best entry (retired on 2026-12-25)",
    ]
