"""Opens SQLite files and brings their tables up to date. Used by every store."""

import sqlite3
import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

# How long a write waits for that of another connection before it fails. Every write is short, but
# a check on demand and the download of company profiles write side by side.
_BUSY_TIMEOUT_SECONDS = 5.0
# The first requests of the web app arrive together. Without the lock two of them would read the
# same old version and both run the steps after it.
_MIGRATION_LOCK = threading.Lock()


class DatabaseVersionError(Exception):
    """The database was written by a newer version of the application."""


def open_database(path: Path, migrations: Sequence[str]) -> sqlite3.Connection:
    """Open a database file, creating or migrating it if needed.

    Args:
        path: The database file; its folder is created if it is missing.
        migrations: SQL steps in order: step N brings a database to version N. A
            released step is never edited; a change to the tables is a new step at
            the end.

    Raises:
        DatabaseVersionError: If the file is newer than the last step.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=_BUSY_TIMEOUT_SECONDS)
    connection.row_factory = sqlite3.Row
    try:
        with _MIGRATION_LOCK:
            _migrate(connection, path, migrations)
        connection.execute("PRAGMA journal_mode = WAL")
    except Exception:
        connection.close()
        raise
    return connection


def insert_rows(
    connection: sqlite3.Connection,
    table: str,
    rows: Sequence[dict[str, object]],
    *,
    ignore_existing: bool = False,
) -> int | None:
    """Insert rows given as column values and return the id of the last one.

    With `ignore_existing`, a row that a unique constraint refuses is left out.
    """
    row_id = None
    insert = "INSERT OR IGNORE" if ignore_existing else "INSERT"
    for row in rows:
        names = ", ".join(row)
        places = ", ".join(f":{name}" for name in row)
        cursor = connection.execute(f"{insert} INTO {table} ({names}) VALUES ({places})", row)
        row_id = cursor.lastrowid
    return row_id


def moment_text(moment: datetime) -> str:
    """Write a moment in UTC, so that the stored texts sort by time and start with the day."""
    return moment.astimezone(UTC).isoformat(timespec="microseconds")


def _migrate(connection: sqlite3.Connection, path: Path, migrations: Sequence[str]) -> None:
    """Run the migration steps that the database has not had yet."""
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version > len(migrations):
        raise DatabaseVersionError(
            f"{path} has schema version {version}, but this version of the application "
            f"only knows versions up to {len(migrations)}. Update the application."
        )
    for number, step in enumerate(migrations[version:], start=version + 1):
        connection.executescript(f"BEGIN; {step} PRAGMA user_version = {number}; COMMIT;")
