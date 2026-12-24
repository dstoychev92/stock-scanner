"""Company profiles in the application's database. Append-only, like the company snapshots."""

from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path
from sqlite3 import Row

from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.storage.app_store import open_app_database
from stock_scanner.storage.download_log import DownloadLog, FetchFailure
from stock_scanner.storage.sqlite import insert_rows, moment_text

# Beside MAX, SQLite takes the other columns from the row that has it.
_NEWEST = "SELECT *, MAX(fetched_at) FROM company_profiles"


@dataclass(frozen=True)
class StoredProfile:
    """The profile of one company as one download returned it."""

    ticker: str
    fetched_at: datetime
    profile: CompanyProfile


class ProfileStore:
    """Adds and reads company profiles."""

    def __init__(self, path: Path) -> None:
        """Open the application's database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_app_database(path)
        self._downloads = DownloadLog(
            self._connection, "company_profiles", "company_profile_failures"
        )

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    def add(self, stored: StoredProfile) -> None:
        """Add the result of one download, whatever is stored for the ticker already."""
        row = {
            "ticker": stored.ticker,
            "fetched_at": moment_text(stored.fetched_at),
            **asdict(stored.profile),
        }
        with self._connection as connection:
            insert_rows(connection, "company_profiles", [row])

    def newest(self, ticker: str) -> StoredProfile | None:
        """Return the newest profile of a ticker, however old; None if there is none."""
        row = self._connection.execute(
            f"{_NEWEST} WHERE ticker = ? GROUP BY ticker", (ticker,)
        ).fetchone()
        return None if row is None else _to_profile(row)

    def all_newest(self) -> dict[str, StoredProfile]:
        """Return the newest profile of every ticker."""
        rows = self._connection.execute(f"{_NEWEST} GROUP BY ticker")
        return {row["ticker"]: _to_profile(row) for row in rows}

    def last_fetches(self) -> dict[str, datetime]:
        """Return when the profile of every ticker was last downloaded."""
        return self._downloads.last_fetches()

    def add_failure(self, ticker: str, failed_at: datetime, reason: str) -> None:
        """Record that a download of a ticker's profile failed."""
        self._downloads.add_failure(ticker, failed_at, reason)

    def failures(self) -> dict[str, FetchFailure]:
        """Return the tickers whose last download failed."""
        return self._downloads.failures()


def _to_profile(row: Row) -> StoredProfile:
    return StoredProfile(
        ticker=row["ticker"],
        fetched_at=datetime.fromisoformat(row["fetched_at"]),
        profile=CompanyProfile(**{field.name: row[field.name] for field in fields(CompanyProfile)}),
    )
