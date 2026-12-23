"""The storage of the history log: complete snapshots that nothing can change."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

from stock_scanner.history.entry import LogSource, Track
from stock_scanner.storage import app_store
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.sqlite import open_database
from tests.history_helpers import DAY, log_entry, outcome, written


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "app.sqlite"


@pytest.fixture
def history(path: Path) -> Iterator[HistoryStore]:
    with closing(HistoryStore(path)) as store:
        yield store


def test_round_trip(history: HistoryStore) -> None:
    explained = log_entry(explanation=written(points=-10))
    excluded = log_entry(
        "BBB",
        ratings={},
        quality=None,
        group_scores={},
        signals=(),
        close=None,
        exclusion_reasons=("stale",),
        invalidation=None,
        headlines=(),
        top_group=False,
    )
    history.add_entries([explained, excluded])
    [first] = history.entries("AAA")
    assert first == explained
    assert first.id == 1
    assert history.entries("BBB") == [excluded]
    assert history.entries("CCC") == []
    assert history.explained_entries(Track.MAIN) == [explained]
    assert history.newest_entries(DAY, LogSource.DAILY_RUN, Track.MAIN) == {
        "AAA": explained,
        "BBB": excluded,
    }
    assert history.top_stocks_between(DAY, DAY, Track.MAIN) == ["AAA"]


def test_the_parts_of_a_rating_are_stored_apart(history: HistoryStore, path: Path) -> None:
    history.add_entries([log_entry(explanation=written(points=-10))])
    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute(
            "SELECT all_groups_base, news_adjustment, all_groups_final, best_entry_base,"
            " best_entry_final, all_groups_timing, quality FROM history_log"
        ).fetchone()
    assert row == (50.0, -10, 40.0, 60.0, 50.0, 40.0, 62.5)


def test_outcomes_round_trip_and_what_is_missing(history: HistoryStore) -> None:
    history.add_entries([log_entry(), log_entry(), log_entry("BBB")])
    known, never = outcome(), outcome("BBB", change=None)
    history.add_outcomes([known, never])
    assert history.outcomes() == [known, never]
    assert history.outcomes("BBB") == [never]
    assert history.without_outcome([5, 20]) == [("AAA", DAY, 5), ("BBB", DAY, 5)]


@pytest.mark.parametrize("table", ["history_log", "history_outcomes"])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE {} SET ticker = 'ZZZ'",
        "UPDATE {} SET ticker = 'ZZZ' WHERE id = 1",
        "DELETE FROM {}",
        "DELETE FROM {} WHERE id = 1",
        "INSERT OR REPLACE INTO {0} SELECT * FROM {0}",
        "REPLACE INTO {0} SELECT * FROM {0} WHERE id = 1",
    ],
)
def test_the_database_refuses_every_change(
    history: HistoryStore, path: Path, table: str, statement: str
) -> None:
    history.add_entries([log_entry(explanation=written())])
    history.add_outcomes([outcome()])
    with closing(sqlite3.connect(path)) as connection:
        before = connection.execute(f"SELECT * FROM {table}").fetchall()
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(statement.format(table))
        connection.commit()
        assert connection.execute(f"SELECT * FROM {table}").fetchall() == before


def test_an_outcome_cannot_be_replaced_under_a_new_id(history: HistoryStore, path: Path) -> None:
    history.add_outcomes([outcome()])
    with pytest.raises(sqlite3.IntegrityError):
        history.add_outcomes([outcome(change=9.0)])
    with (
        closing(sqlite3.connect(path)) as connection,
        pytest.raises(sqlite3.IntegrityError, match="append-only"),
    ):
        connection.execute(
            "INSERT OR REPLACE INTO history_outcomes"
            " (ticker, scan_date, horizon, target_date, state, return_percent, filled_at)"
            " VALUES ('AAA', '2024-06-14', 20, '2024-07-15', 'known', 9.0, 'x')"
        )
    assert history.outcomes() == [outcome()]


def test_entries_are_added_all_or_none(history: HistoryStore) -> None:
    broken = log_entry("BBB", explanation=written(), adjustment=None)
    with pytest.raises(sqlite3.IntegrityError):
        history.add_entries([log_entry(), broken])
    assert history.entry_count() == 0


def test_a_database_of_version_8_keeps_its_rows(path: Path) -> None:
    old = open_database(path, app_store._MIGRATIONS[:8])
    old.execute("INSERT INTO company_fetch_failures VALUES (1, 'AAA', '2024-06-14', 'down')")
    old.commit()
    assert old.execute("PRAGMA user_version").fetchone()[0] == 8
    old.close()
    with closing(HistoryStore(path)) as store:
        assert store.latest_scan_date() is None
        store.add_entries([log_entry()])
        assert store.latest_scan_date() == date(2024, 6, 14)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
        assert connection.execute("SELECT ticker FROM company_fetch_failures").fetchall() == [
            ("AAA",)
        ]
