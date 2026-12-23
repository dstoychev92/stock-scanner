"""The local price cache in SQLite.

The cache can always be rebuilt by downloading again. Tickers are never removed
from it, also not when they leave the universe.
"""

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from stock_scanner.prices.provider import BAR_COLUMNS

# Migration steps in order: step N brings a database to version N. A released step
# is never edited; a change to the tables is a new step at the end.
_MIGRATIONS = [
    """
CREATE TABLE daily_bars (
    ticker TEXT NOT NULL,
    date TEXT NOT NULL,
    open REAL,
    high REAL,
    low REAL,
    close REAL NOT NULL,
    adj_close REAL NOT NULL,
    volume INTEGER,
    PRIMARY KEY (ticker, date)
) WITHOUT ROWID;

CREATE TABLE corporate_actions (
    ticker TEXT NOT NULL,
    date TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('split', 'dividend')),
    value REAL NOT NULL,
    PRIMARY KEY (ticker, date, kind)
) WITHOUT ROWID;

CREATE TABLE ticker_status (
    ticker TEXT PRIMARY KEY,
    first_date TEXT,
    last_date TEXT,
    history_start_requested TEXT,
    last_attempt_at TEXT NOT NULL,
    last_success_at TEXT,
    last_error TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;

CREATE TABLE download_runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    target_session TEXT NOT NULL,
    tickers_requested INTEGER NOT NULL,
    tickers_up_to_date INTEGER,
    tickers_updated INTEGER,
    tickers_refetched INTEGER,
    tickers_failed INTEGER,
    tickers_behind INTEGER,
    tickers_not_attempted INTEGER,
    rows_written INTEGER,
    aborted INTEGER
);
""",
]

_LOAD_BARS = """
SELECT b.date, b.open, b.high, b.low, b.close, b.adj_close, b.volume,
       COALESCE(d.value, 0.0) AS dividend, COALESCE(s.value, 0.0) AS split_ratio
FROM daily_bars b
LEFT JOIN corporate_actions d
    ON d.ticker = b.ticker AND d.date = b.date AND d.kind = 'dividend'
LEFT JOIN corporate_actions s
    ON s.ticker = b.ticker AND s.date = b.date AND s.kind = 'split'
WHERE b.ticker = :ticker
    AND (:start IS NULL OR b.date >= :start)
    AND (:end IS NULL OR b.date <= :end)
ORDER BY b.date
"""


@dataclass(frozen=True)
class TickerStatus:
    """What the cache holds for one ticker and how its last download went.

    `last_error` is None if the last download succeeded. `consecutive_failures`
    counts the runs since the last success in which the provider answered without
    this ticker. Other failures, such as an outage, leave it unchanged.
    """

    ticker: str
    first_date: date | None
    last_date: date | None
    history_start_requested: date | None
    last_attempt_at: datetime
    last_success_at: datetime | None
    last_error: str | None
    consecutive_failures: int


@dataclass(frozen=True)
class RunCounts:
    """Totals of one download run, in tickers except for `rows_written`."""

    up_to_date: int
    updated: int
    refetched: int
    failed: int
    behind: int
    not_attempted: int
    rows_written: int


class PriceStoreVersionError(Exception):
    """The database was written by a newer version of the application."""


class PriceStore:
    """Reads and writes the price cache."""

    def __init__(self, path: Path) -> None:
        """Open the database file, creating or migrating it if needed.

        Raises:
            PriceStoreVersionError: If the file is newer than this code.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(path)
        self._connection.row_factory = sqlite3.Row
        try:
            _migrate(self._connection, path)
            self._connection.execute("PRAGMA journal_mode = WAL")
        except Exception:
            self._connection.close()
            raise

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    # Bars

    def upsert_bars(self, ticker: str, bars: pd.DataFrame) -> int:
        """Add bars to a ticker's history, replacing those on the same dates.

        Also records the download as successful. Returns the number of rows written.
        """
        with self._connection as connection:
            days = [(ticker, day) for day in _iso_days(bars)]
            connection.executemany(
                "DELETE FROM corporate_actions WHERE ticker = ? AND date = ?", days
            )
            _insert_bars(connection, ticker, bars)
            _record_success(connection, ticker)
        return len(bars)

    def replace_history(self, ticker: str, bars: pd.DataFrame, history_start: date) -> int:
        """Replace a ticker's whole history in one transaction.

        Also records the download as successful. Returns the number of rows written.

        Args:
            ticker: Canonical ticker.
            bars: The complete new history.
            history_start: First date that was requested; the data may start later.
        """
        with self._connection as connection:
            connection.execute("DELETE FROM daily_bars WHERE ticker = ?", (ticker,))
            connection.execute("DELETE FROM corporate_actions WHERE ticker = ?", (ticker,))
            _insert_bars(connection, ticker, bars)
            _record_success(connection, ticker)
            connection.execute(
                "UPDATE ticker_status SET history_start_requested = ? WHERE ticker = ?",
                (history_start.isoformat(), ticker),
            )
        return len(bars)

    def load_bars(
        self, ticker: str, start: date | None = None, end: date | None = None
    ) -> pd.DataFrame:
        """Return a ticker's bars from `start` to `end`, both inclusive and optional.

        The frame has the shape described in `PriceBatch`; it is empty if nothing
        is cached.
        """
        parameters = {
            "ticker": ticker,
            "start": start.isoformat() if start else None,
            "end": end.isoformat() if end else None,
        }
        with closing(self._connection.execute(_LOAD_BARS, parameters)) as cursor:
            rows = [tuple(row) for row in cursor]
        frame = pd.DataFrame(rows, columns=["date", *BAR_COLUMNS])
        frame["date"] = pd.to_datetime(frame["date"], format="%Y-%m-%d")
        return frame.set_index("date").astype(float)

    def last_bar(self, ticker: str) -> pd.Series:
        """Return the newest cached bar of a ticker; its name is the session date.

        Raises:
            KeyError: If nothing is cached for the ticker.
        """
        row = self._connection.execute(
            "SELECT MAX(date) FROM daily_bars WHERE ticker = ?", (ticker,)
        ).fetchone()
        if row[0] is None:
            raise KeyError(ticker)
        return self.load_bars(ticker, start=date.fromisoformat(row[0])).iloc[0]

    def load_many(
        self, tickers: Iterable[str], start: date | None = None, end: date | None = None
    ) -> dict[str, pd.DataFrame]:
        """Return the bars of every ticker that has any in the range."""
        frames = {ticker: self.load_bars(ticker, start, end) for ticker in tickers}
        return {ticker: frame for ticker, frame in frames.items() if not frame.empty}

    def row_counts(self) -> dict[str, int]:
        """Return the number of cached bars per ticker."""
        rows = self._connection.execute("SELECT ticker, COUNT(*) FROM daily_bars GROUP BY ticker")
        return {ticker: count for ticker, count in rows}

    # Status

    def statuses(self) -> dict[str, TickerStatus]:
        """Return the status, with the first and last cached date, of every known ticker."""
        rows = self._connection.execute("SELECT * FROM ticker_status ORDER BY ticker")
        return {row["ticker"]: _to_status(row) for row in rows}

    def record_failure(self, ticker: str, error: str, *, missing: bool) -> None:
        """Record a failed download. Cached bars are not touched.

        Args:
            ticker: Canonical ticker.
            error: Why it failed.
            missing: Whether the provider answered but had nothing for this ticker.
                Only that increases `consecutive_failures`.
        """
        with self._connection as connection:
            connection.execute(
                """
                INSERT INTO ticker_status
                    (ticker, last_attempt_at, last_error, consecutive_failures)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (ticker) DO UPDATE SET
                    last_attempt_at = excluded.last_attempt_at,
                    last_error = excluded.last_error,
                    consecutive_failures = consecutive_failures + excluded.consecutive_failures
                """,
                (ticker, _utc_now(), error, int(missing)),
            )

    # Runs

    def start_run(self, target_session: date, tickers_requested: int) -> int:
        """Record the start of a download run and return its id."""
        with self._connection as connection:
            cursor = connection.execute(
                "INSERT INTO download_runs (started_at, target_session, tickers_requested) "
                "VALUES (?, ?, ?)",
                (_utc_now(), target_session.isoformat(), tickers_requested),
            )
        return int(cursor.lastrowid or 0)

    def finish_run(self, run_id: int, counts: RunCounts, *, aborted: bool) -> None:
        """Record the end of a download run. A run without an end was interrupted."""
        with self._connection as connection:
            connection.execute(
                """
                UPDATE download_runs SET
                    finished_at = ?, tickers_up_to_date = ?, tickers_updated = ?,
                    tickers_refetched = ?, tickers_failed = ?, tickers_behind = ?,
                    tickers_not_attempted = ?, rows_written = ?, aborted = ?
                WHERE id = ?
                """,
                (
                    _utc_now(),
                    counts.up_to_date,
                    counts.updated,
                    counts.refetched,
                    counts.failed,
                    counts.behind,
                    counts.not_attempted,
                    counts.rows_written,
                    aborted,
                    run_id,
                ),
            )

    def runs(self) -> pd.DataFrame:
        """Return all download runs, oldest first."""
        return pd.read_sql_query("SELECT * FROM download_runs ORDER BY id", self._connection)


def _migrate(connection: sqlite3.Connection, path: Path) -> None:
    """Run the migration steps that the database has not had yet."""
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version > len(_MIGRATIONS):
        raise PriceStoreVersionError(
            f"{path} has schema version {version}, but this version of the application "
            f"only knows versions up to {len(_MIGRATIONS)}. Update the application, or "
            "delete the file to download the prices again."
        )
    for number, step in enumerate(_MIGRATIONS[version:], start=version + 1):
        connection.executescript(f"BEGIN; {step} PRAGMA user_version = {number}; COMMIT;")


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _iso_days(bars: pd.DataFrame) -> list[str]:
    return [day.date().isoformat() for day in bars.index]


def _insert_bars(connection: sqlite3.Connection, ticker: str, bars: pd.DataFrame) -> None:
    days = _iso_days(bars)
    # NaN becomes NULL: an index such as ^VIX may have no volume.
    values = bars[BAR_COLUMNS].astype(object).where(bars[BAR_COLUMNS].notna(), None)
    rows = list(zip(days, *(values[column] for column in BAR_COLUMNS), strict=True))
    connection.executemany(
        "INSERT OR REPLACE INTO daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(ticker, *row[:7]) for row in rows],
    )
    for kind, column in (("dividend", "dividend"), ("split", "split_ratio")):
        connection.executemany(
            "INSERT INTO corporate_actions VALUES (?, ?, ?, ?)",
            [
                (ticker, day, kind, float(value))
                for day, value in zip(days, bars[column], strict=True)
                if value
            ],
        )


def _record_success(connection: sqlite3.Connection, ticker: str) -> None:
    connection.execute(
        """
        INSERT INTO ticker_status
            (ticker, first_date, last_date, last_attempt_at, last_success_at)
        SELECT :ticker, MIN(date), MAX(date), :now, :now
        FROM daily_bars WHERE ticker = :ticker
        ON CONFLICT (ticker) DO UPDATE SET
            first_date = excluded.first_date,
            last_date = excluded.last_date,
            last_attempt_at = excluded.last_attempt_at,
            last_success_at = excluded.last_success_at,
            last_error = NULL,
            consecutive_failures = 0
        """,
        {"ticker": ticker, "now": _utc_now()},
    )


def _to_status(row: sqlite3.Row) -> TickerStatus:
    def day(column: str) -> date | None:
        return date.fromisoformat(row[column]) if row[column] else None

    return TickerStatus(
        ticker=row["ticker"],
        first_date=day("first_date"),
        last_date=day("last_date"),
        history_start_requested=day("history_start_requested"),
        last_attempt_at=datetime.fromisoformat(row["last_attempt_at"]),
        last_success_at=(
            datetime.fromisoformat(row["last_success_at"]) if row["last_success_at"] else None
        ),
        last_error=row["last_error"],
        consecutive_failures=row["consecutive_failures"],
    )
