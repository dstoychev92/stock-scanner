import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from stock_scanner.prices import store as store_module
from stock_scanner.prices.store import PriceStore, PriceStoreVersionError
from stock_scanner.storage.sqlite import open_database
from tests.helpers import make_bars

START = date(2014, 6, 12)


def test_bars_round_trip(store: PriceStore) -> None:
    bars = make_bars(
        {"2024-06-10": 0.1 + 0.2, "2024-06-11": 12.5},
        dividend={"2024-06-11": 0.24},
        split_ratio={"2024-06-10": 10.0},
        volume={"2024-06-11": np.nan},
    )
    assert store.replace_history("AAA", bars, START) == 2
    pd.testing.assert_frame_equal(
        store.load_bars("AAA"), bars, check_freq=False, check_index_type=False
    )


def test_date_range_is_inclusive(store: PriceStore) -> None:
    store.replace_history("AAA", make_bars({f"2024-06-1{n}": 10.0 for n in range(5)}), START)
    loaded = store.load_bars("AAA", date(2024, 6, 11), date(2024, 6, 13))
    assert [day.day for day in loaded.index] == [11, 12, 13]
    assert list(store.load_many(["AAA", "UNKNOWN"])) == ["AAA"]
    assert store.load_bars("UNKNOWN").empty


def test_last_bar(store: PriceStore) -> None:
    store.replace_history("AAA", make_bars({"2024-06-10": 10, "2024-06-11": 11}), START)
    assert store.last_bar("AAA")["close"] == 11
    with pytest.raises(KeyError):
        store.last_bar("UNKNOWN")


def test_upsert_replaces_bars_and_actions_of_the_same_day(store: PriceStore) -> None:
    first = make_bars({"2024-06-10": 10, "2024-06-11": 11}, dividend={"2024-06-11": 1.0})
    store.replace_history("AAA", first, START)
    store.upsert_bars("AAA", make_bars({"2024-06-11": 11.5, "2024-06-12": 12}))
    loaded = store.load_bars("AAA")
    assert loaded["close"].tolist() == [10, 11.5, 12]
    assert loaded["dividend"].tolist() == [0, 0, 0]


def test_replacement_is_all_or_nothing(store: PriceStore) -> None:
    store.replace_history("AAA", make_bars({"2024-06-10": 10}), START)
    broken = make_bars({"2024-06-11": 11, "2024-06-12": 12}, close={"2024-06-12": np.nan})
    with pytest.raises(Exception, match="NOT NULL"):
        store.replace_history("AAA", broken, START)
    assert store.load_bars("AAA")["close"].tolist() == [10]


def test_status_after_success_and_failures(store: PriceStore) -> None:
    store.replace_history("AAA", make_bars({"2024-06-10": 10, "2024-06-11": 11}), START)
    store.record_failure("AAA", "first", missing=True)
    store.record_failure("AAA", "second", missing=True)
    store.record_failure("AAA", "outage", missing=False)
    status = store.statuses()["AAA"]
    assert (status.first_date, status.last_date) == (date(2024, 6, 10), date(2024, 6, 11))
    assert status.history_start_requested == START
    assert (status.last_error, status.consecutive_failures) == ("outage", 2)
    assert status.last_attempt_at.utcoffset() is not None

    store.upsert_bars("AAA", make_bars({"2024-06-12": 12}))
    status = store.statuses()["AAA"]
    assert status.last_date == date(2024, 6, 12)
    assert status.history_start_requested == START
    assert (status.last_error, status.consecutive_failures) == (None, 0)


def test_opening_an_existing_database_keeps_it(tmp_path: Path) -> None:
    path = tmp_path / "folder" / "prices.sqlite"
    first = PriceStore(path)
    first.replace_history("AAA", make_bars({"2024-06-10": 10}), START)
    first.close()
    second = PriceStore(path)
    assert second.row_counts() == {"AAA": 1}
    second.close()


def schema_version(path: Path) -> int:
    connection = sqlite3.connect(path)
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    connection.close()
    return version


def test_migrations_run_once_and_in_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "prices.sqlite"
    PriceStore(path).close()
    assert schema_version(path) == len(store_module._MIGRATIONS)

    # Neither step could run twice: the table and the column would exist already.
    added = [*store_module._MIGRATIONS, "ALTER TABLE ticker_status ADD COLUMN note TEXT;"]
    monkeypatch.setattr(store_module, "_MIGRATIONS", added)
    PriceStore(path).close()
    PriceStore(path).close()
    assert schema_version(path) == len(added)


def test_an_old_file_opened_by_several_threads_is_migrated_once(tmp_path: Path) -> None:
    # As when the first page of the web app sends its requests together after an update.
    steps = ["CREATE TABLE a (x);", *(f"ALTER TABLE a ADD COLUMN c{n};" for n in range(20))]
    for round_number in range(20):
        path = tmp_path / f"{round_number}.sqlite"
        open_database(path, steps[:1]).close()
        start = threading.Barrier(8)

        def open_together(path: Path = path, start: threading.Barrier = start) -> None:
            start.wait()
            open_database(path, steps).close()

        with ThreadPoolExecutor(8) as pool:
            for opened in [pool.submit(open_together) for _ in range(8)]:
                opened.result()
        assert schema_version(path) == len(steps)


def test_failed_migration_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "prices.sqlite"
    PriceStore(path).close()
    before = schema_version(path)
    broken = [*store_module._MIGRATIONS, "CREATE TABLE extra (a); CREATE TABLE extra (a);"]
    monkeypatch.setattr(store_module, "_MIGRATIONS", broken)
    with pytest.raises(sqlite3.OperationalError):
        PriceStore(path)
    assert schema_version(path) == before
    connection = sqlite3.connect(path)
    assert (
        connection.execute("SELECT name FROM sqlite_master WHERE name = 'extra'").fetchall() == []
    )
    connection.close()


def test_newer_database_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "prices.sqlite"
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA user_version = 999")
    connection.close()
    with pytest.raises(PriceStoreVersionError, match="999"):
        PriceStore(path)
