"""The shared way to open a database, used by both stores."""

import sqlite3
import threading
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from stock_scanner.market_conditions import MarketDay
from stock_scanner.prices.store import PriceStore
from stock_scanner.scan import ScanCounts, ScanResult
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore, no_scan_text
from stock_scanner.storage.sqlite import DatabaseVersionError, open_database
from stock_scanner.texts import NO_SCAN_TEXT, OLD_SCAN_TEXT
from tests.rating_helpers import rated_row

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


@pytest.mark.parametrize(("store", "newest"), [(PriceStore, 1), (AppStore, 16)])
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


OLD_DAY = date(2024, 6, 14)


def old_database(path: Path, version: int) -> None:
    """Make a database of an earlier version with one scan from then."""
    old = open_database(path, app_store._MIGRATIONS[:version])
    old.execute(
        "INSERT INTO scan_runs (id, scan_date, created_at, preset, members, eligible,"
        " excluded_by_reason, market, change_sessions)"
        " VALUES (1, '2024-06-14', '2024-06-15T08:00:00+00:00', 'small',"
        ' 2, 1, \'{"price": 1}\', \'{"score": 50.0, "components": {}, "figures": {},'
        ' "mkt": true, "text": ""}\', 5)'
    )
    old.execute(
        "INSERT INTO scan_results (run_id, ticker, name, sector, close, eligible,"
        " exclusion_reasons, all_groups_timing, all_groups_buy, best_entry_timing, best_entry_buy,"
        " group_scores, signals, details)"
        " VALUES (1, 'AAA', 'Alpha', 'Tech', 10.5, 1, '[]', 25.0, 25.0, 37.5, 37.5,"
        " '{\"trend\": 50.0}', '[\"T1\"]', '{\"rsi\": 61.0}')"
    )
    old.commit()
    old.close()


@pytest.mark.parametrize("version", [1, 12])
def test_a_scan_from_before_the_strategies_is_like_no_scan(tmp_path: Path, version: int) -> None:
    path = tmp_path / "app.sqlite"
    old_database(path, version)
    store = AppStore(path)
    assert store.latest_scan() is None
    assert store.find_run() is None
    assert store.scan_for_date(OLD_DAY) is None
    # What to say about it: that a scan must be run, or that this one is not shown.
    assert no_scan_text(store) == OLD_SCAN_TEXT
    assert "2024-06-14 was made before the strategy ratings" in no_scan_text(store, OLD_DAY)
    assert no_scan_text(store, date(2024, 6, 13)) == "No scan is stored for 2024-06-13."
    [run] = store.scan_runs()
    assert (run.scan_date, run.min_rating) == (OLD_DAY, None)
    store.close()
    # Nothing of it was changed.
    raw = sqlite3.connect(path)
    kept = "SELECT all_groups_buy, best_entry_buy, ratings, best_strategy FROM scan_results"
    assert raw.execute(kept).fetchall() == [(25.0, 37.5, None, None)]
    raw.close()


def test_a_new_scan_beside_an_old_one(tmp_path: Path) -> None:
    path = tmp_path / "app.sqlite"
    old_database(path, 12)
    store = AppStore(path)
    scan = ScanResult(
        scan_date=OLD_DAY,
        created_at=datetime(2024, 6, 16, tzinfo=UTC),
        preset="small",
        counts=ScanCounts(2, 2, {}),
        market=MarketDay(None, {}, {}, None, ""),
        change_sessions=5,
        min_rating=50.0,
        rows=[rated_row("AAA", 80, 40, 20, 2.5), rated_row("BBB", 10, 40, 20)],
        excluded=[],
    )
    assert store.save_scan(scan) == 2
    assert store.latest_scan() == store.scan_for_date(OLD_DAY) == scan
    assert [row.best_strategy for row in scan.rows] == ["short_term", None]
    store.close()


def test_a_store_without_any_scan(tmp_path: Path) -> None:
    store = AppStore(tmp_path / "app.sqlite")
    assert no_scan_text(store) == NO_SCAN_TEXT
    store.close()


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
