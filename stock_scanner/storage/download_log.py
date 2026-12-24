"""When something was last downloaded per ticker, and the downloads that failed since then."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from stock_scanner.storage.sqlite import insert_rows, moment_text


@dataclass(frozen=True)
class FetchFailure:
    """The last failure of a ticker, and how often it has failed since its last success."""

    ticker: str
    failed_at: datetime
    reason: str
    consecutive_failures: int


class DownloadLog:
    """Reads the times of one table of downloads and keeps a table of failed ones beside it."""

    def __init__(self, connection: sqlite3.Connection, downloads: str, failures: str) -> None:
        """Use two tables of an open database.

        Args:
            connection: The database.
            downloads: Name of the table of downloads, with `ticker` and `fetched_at`.
            failures: Name of the table of failures: `ticker`, `failed_at` and `reason`.
        """
        self._connection = connection
        self._downloads_table = downloads
        self._failures_table = failures

    def last_fetches(self) -> dict[str, datetime]:
        """Return when the last successful download of every ticker was."""
        rows = self._connection.execute(
            f"SELECT ticker, MAX(fetched_at) AS fetched_at FROM {self._downloads_table}"
            " GROUP BY ticker"
        )
        return {row["ticker"]: datetime.fromisoformat(row["fetched_at"]) for row in rows}

    def add_failure(self, ticker: str, failed_at: datetime, reason: str) -> None:
        """Record that a download failed."""
        row = {"ticker": ticker, "failed_at": moment_text(failed_at), "reason": reason}
        with self._connection as connection:
            insert_rows(connection, self._failures_table, [row])

    def failures(self) -> dict[str, FetchFailure]:
        """Return the tickers whose last download failed."""
        rows = self._connection.execute(
            "SELECT f.ticker, f.failed_at, f.reason,"
            " COUNT(*) OVER (PARTITION BY f.ticker) AS failures"
            f" FROM {self._failures_table} f WHERE f.failed_at > COALESCE("
            f"(SELECT MAX(d.fetched_at) FROM {self._downloads_table} d WHERE d.ticker = f.ticker),"
            " '') ORDER BY f.id"
        )
        # Later rows replace earlier ones, so the last failure stays.
        return {
            row["ticker"]: FetchFailure(
                row["ticker"],
                datetime.fromisoformat(row["failed_at"]),
                row["reason"],
                row["failures"],
            )
            for row in rows
        }
