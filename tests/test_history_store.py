"""The storage of the history log: complete snapshots that nothing can change."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

from stock_scanner.check.reaction import MissingFigure, Move, Reaction
from stock_scanner.check.result import CheckParts, ReactionStatement, Topic
from stock_scanner.history.entry import LoggedCheck, LoggedRating, LogSource, Track
from stock_scanner.storage import app_store
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.sqlite import open_database
from stock_scanner.strategies import rating_name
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
        ratings, *rest = connection.execute(
            "SELECT ratings, best_strategy, news_adjustment, quality, all_groups_base"
            " FROM history_log"
        ).fetchone()
    assert json.loads(ratings) == {
        "short_term": {"signs": 40.0, "base": 50.0, "final": 40.0, "signs_only": False},
        "medium_term": {"signs": 45.0, "base": 60.0, "final": 50.0, "signs_only": False},
        "long_term": {"signs": 50.0, "base": 70.0, "final": 60.0, "signs_only": False},
    }
    assert rest == ["long_term", -10, 62.5, None]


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
        assert store.latest_scan_date(LogSource.DAILY_RUN) is None
        store.add_entries([log_entry()])
        assert store.latest_scan_date(LogSource.DAILY_RUN) == date(2024, 6, 14)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 17
        assert connection.execute("SELECT ticker FROM company_fetch_failures").fetchall() == [
            ("AAA",)
        ]


def test_a_check_round_trips(history: HistoryStore) -> None:
    first = Move(start=date(2024, 6, 12), end=DAY, stock=0.1, benchmark=0.01, difference=0.09)
    later = Move(start=DAY, end=date(2024, 6, 20), missing=MissingFigure.NOT_FINISHED)
    check = LoggedCheck(
        parts=CheckParts(
            what_happened=[Topic(title="Order", text="It was won.", sources=[])],
            price_reaction=[ReactionStatement(text="It rose.", sessions=[DAY])],
            what_to_watch=["The report."],
        ),
        reactions=(
            Reaction(session=DAY, news_ids=["N1"], news_count=1, first_day=first, following=later),
        ),
    )
    entry = log_entry(
        explanation=written(), source=LogSource.CHECK_ON_DEMAND, top_group=False, check=check
    )
    history.add_entries([entry])
    assert history.entries("AAA") == [entry]
    # It is neither a top stock nor the state of a daily run.
    assert history.top_stocks_between(DAY, DAY, Track.MAIN) == []
    assert history.newest_entries(DAY, LogSource.DAILY_RUN, Track.MAIN) == {}
    assert history.latest_scan_date(LogSource.DAILY_RUN) is None


def test_a_database_of_version_9_keeps_its_log(path: Path) -> None:
    with closing(open_database(path, app_store._MIGRATIONS[:9])) as old:
        old.execute(
            "INSERT INTO history_log (logged_at, scan_date, ticker, source, track, top_group,"
            " name, sector, close, group_scores, signals, exclusion_reasons, headlines)"
            " VALUES ('2024-06-14T22:00:00+00:00', '2024-06-14', 'AAA', 'daily_run', 'main', 1,"
            " 'Alpha', 'Tech', 10.0, '{}', '[]', '[\"stale\"]', '[]')"
        )
        old.commit()
        before = tuple(old.execute("SELECT * FROM history_log").fetchone())
    with closing(HistoryStore(path)) as store:
        [entry] = store.entries("AAA")
        assert (entry.source, entry.close, entry.check) == (LogSource.DAILY_RUN, 10.0, None)
    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute("SELECT * FROM history_log").fetchone()
        assert row == (*before, *[None] * 8, 0, 0, 0, 0, 0)
        assert connection.execute("SELECT COUNT(*) FROM checks").fetchone() == (0,)
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE history_log SET check_parts = 'x'")


def test_the_ratings_of_a_database_of_version_12_stay_readable(path: Path) -> None:
    with closing(open_database(path, app_store._MIGRATIONS[:12])) as old:
        old.execute(
            "INSERT INTO history_log (logged_at, scan_date, ticker, source, track, top_group,"
            " name, sector, close, all_groups_timing, all_groups_base, all_groups_final,"
            " best_entry_timing, best_entry_base, best_entry_final,"
            " group_scores, signals, exclusion_reasons, headlines)"
            " VALUES ('2024-06-14T22:00:00+00:00', '2024-06-14', 'AAA', 'daily_run', 'main', 1,"
            " 'Alpha', 'Tech', 10.0, 40, 50, 45, 60, 70, 65, '{}', '[\"T1\"]', '[]', '[]')"
        )
        old.commit()
        before = tuple(old.execute("SELECT * FROM history_log").fetchone())
    new = log_entry(day=date(2024, 6, 17))
    with closing(HistoryStore(path)) as store:
        store.add_entries([new])
        newest, entry = store.entries("AAA")
    assert newest == new
    assert entry.ratings == {
        "all_groups": LoggedRating(signs=40, base=50, final=45, signs_only=True),
        "best_entry": LoggedRating(signs=60, base=70, final=65, signs_only=True),
    }
    assert entry.best_strategy is None
    assert [rating_name(name) for name in entry.ratings] == [
        "All groups (retired on 2026-12-25)",
        "Best entry (retired on 2026-12-25)",
    ]
    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute("SELECT * FROM history_log WHERE id = 1").fetchone()
        assert row == (*before, None, None, None, 0, 0, 0, 0, 0)
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE history_log SET ratings = '{}' WHERE id = 1")
