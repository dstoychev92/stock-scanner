"""The shared way to open a database, used by both stores."""

import sqlite3
import threading
from pathlib import Path

import pytest

from stock_scanner.prices.store import PriceStore
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.sqlite import DatabaseVersionError, open_database

STEPS = ["CREATE TABLE a (x);", "CREATE TABLE b (y);"]


def version(connection: sqlite3.Connection) -> int:
    return connection.execute("PRAGMA user_version").fetchone()[0]


def test_only_pending_steps_run(tmp_path: Path) -> None:
    path = tmp_path / "folder" / "test.sqlite"
    first = open_database(path, STEPS[:1])
    first.execute("INSERT INTO a VALUES (1)")
    first.commit()
    assert version(first) == 1
    first.close()
    second = open_database(path, STEPS)
    assert version(second) == 2
    assert second.execute("SELECT x FROM a").fetchone()["x"] == 1
    second.close()


@pytest.mark.parametrize(("store", "newest"), [(PriceStore, 1), (AppStore, 11)])
def test_both_stores_migrate_and_refuse_a_newer_file(
    tmp_path: Path, store: type[PriceStore] | type[AppStore], newest: int
) -> None:
    path = tmp_path / "test.sqlite"
    store(path).close()
    store(path).close()
    connection = sqlite3.connect(path)
    assert version(connection) == newest
    connection.execute("PRAGMA user_version = 999")
    connection.close()
    with pytest.raises(DatabaseVersionError, match="999"):
        store(path)


def test_a_scan_stored_before_contributions_still_loads(tmp_path: Path) -> None:
    path = tmp_path / "app.sqlite"
    old = open_database(path, app_store._MIGRATIONS[:1])
    old.execute(
        "INSERT INTO scan_runs VALUES (1, '2024-06-14', '2024-06-15T08:00:00+00:00', 'small',"
        ' 2, 1, \'{"price": 1}\', \'{"score": 50.0, "components": {}, "figures": {},'
        ' "mkt": true, "text": ""}\', 5)'
    )
    old.execute(
        "INSERT INTO scan_results VALUES (1, 1, 'AAA', 'Alpha', 'Tech', 10.5, 1, '[]',"
        " 25.0, 25.0, 1, 5.0, 5.0, 37.5, 37.5, 1, NULL, NULL,"
        " '{\"trend\": 50.0}', '[\"T1\"]', '{\"rsi\": 61.0}')"
    )
    old.execute(
        "INSERT INTO scan_results (run_id, ticker, name, sector, eligible, exclusion_reasons)"
        " VALUES (1, 'BBB', 'Beta', 'Tech', 0, '[\"price\"]')"
    )
    old.commit()
    old.close()

    store = AppStore(path)
    scan = store.latest_scan()
    store.close()
    assert scan is not None
    [row] = scan.rows
    assert (row.ticker, row.signals, row.details) == ("AAA", ["T1"], {"rsi": 61.0})
    assert (row.ratings["all_groups"].buy, row.ratings["best_entry"].buy) == (25.0, 37.5)
    for rating in row.ratings.values():
        assert rating.contributions is None
        assert rating.entry_group is None
        assert rating.timing_only
        assert rating.timing_points is rating.quality_points is None
    assert row.quality is row.earnings is None
    assert scan.timing_only
    assert [stock.ticker for stock in scan.excluded] == ["BBB"]


def test_a_write_waits_for_another_one(tmp_path: Path) -> None:
    path = tmp_path / "test.sqlite"
    first, second = open_database(path, STEPS), open_database(path, STEPS)
    waiting = threading.Event()
    failures: list[Exception] = []

    def write() -> None:
        with sqlite3.connect(path) as probe:
            assert probe.execute("SELECT count(*) FROM a").fetchone()[0] == 0  # Reading works.
        probe.close()
        waiting.set()
        connection = open_database(path, STEPS)
        try:
            with connection:
                connection.execute("INSERT INTO a VALUES (2)")
        except Exception as error:
            failures.append(error)
        finally:
            connection.close()

    first.execute("INSERT INTO a VALUES (1)")  # Holds the write lock until the commit.
    thread = threading.Thread(target=write)
    thread.start()
    assert waiting.wait(timeout=10)
    thread.join(timeout=0.2)
    assert thread.is_alive()
    first.commit()
    thread.join(timeout=10)
    assert failures == []
    assert [row["x"] for row in second.execute("SELECT x FROM a")] == [1, 2]
    first.close()
    second.close()
