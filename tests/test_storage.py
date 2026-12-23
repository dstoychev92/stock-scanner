"""The shared way to open a database, used by both stores."""

import sqlite3
from pathlib import Path

import pytest

from stock_scanner.prices.store import PriceStore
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


@pytest.mark.parametrize("store", [PriceStore, AppStore])
def test_both_stores_migrate_and_refuse_a_newer_file(
    tmp_path: Path, store: type[PriceStore] | type[AppStore]
) -> None:
    path = tmp_path / "test.sqlite"
    store(path).close()
    store(path).close()
    connection = sqlite3.connect(path)
    assert version(connection) == 1
    connection.execute("PRAGMA user_version = 999")
    connection.close()
    with pytest.raises(DatabaseVersionError, match="999"):
        store(path)
