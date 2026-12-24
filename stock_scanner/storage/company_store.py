"""Company data in the application's database. Append-only: nothing is updated or deleted.

The provider has no history of its figures, so the snapshots stored here become the app's
own record of what was known when.
"""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime
from pathlib import Path
from sqlite3 import Row
from typing import Literal

from stock_scanner.company.figures import ReportingPeriods
from stock_scanner.company.provider import (
    EarningsDate,
    EarningsSurprise,
    Fundamentals,
    NewsItem,
    SeriesPoint,
)
from stock_scanner.storage.app_store import open_app_database
from stock_scanner.storage.sqlite import insert_rows, moment_text

# The newest fetch that covers a day decides whether there are earnings on that day.
_NEXT_EARNINGS = """
SELECT d.* FROM earnings_dates d
WHERE d.ticker = :ticker AND d.date >= :day AND d.fetch_id = (
    SELECT MAX(f.id) FROM earnings_fetches f
    WHERE (f.ticker IS NULL OR f.ticker = d.ticker)
        AND d.date BETWEEN f.start_date AND f.end_date
)
ORDER BY d.date, d.id LIMIT 1
"""

_FAILURES_SINCE_SUCCESS = """
SELECT f.ticker, f.failed_at, f.reason, COUNT(*) OVER (PARTITION BY f.ticker) AS failures
FROM company_fetch_failures f
WHERE f.failed_at > COALESCE(
    (SELECT MAX(s.fetched_at) FROM company_snapshots s WHERE s.ticker = f.ticker), ''
)
ORDER BY f.id
"""


@dataclass(frozen=True)
class CompanySnapshot:
    """The figures of one company as one download returned them.

    Attributes:
        ticker: Canonical ticker.
        fetched_at: When it was downloaded.
        periods: The newest reporting periods in it.
        figures: Value of every figure by id; None where it could not be computed.
        fundamentals: The provider's values that the figures were computed from.
    """

    ticker: str
    fetched_at: datetime
    periods: ReportingPeriods
    figures: dict[str, float | None]
    fundamentals: Fundamentals


@dataclass(frozen=True)
class FetchFailure:
    """The last failure of a ticker, and how often it has failed since its last snapshot."""

    ticker: str
    failed_at: datetime
    reason: str
    consecutive_failures: int


class CompanyStore:
    """Adds and reads company figures, earnings dates and news."""

    def __init__(self, path: Path) -> None:
        """Open the application's database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_app_database(path)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    # Figures

    def add_snapshot(self, snapshot: CompanySnapshot) -> None:
        """Add the result of one download, whatever is stored for the ticker already."""
        periods = snapshot.periods
        row = {
            "ticker": snapshot.ticker,
            "fetched_at": moment_text(snapshot.fetched_at),
            "latest_quarter": _day(periods.quarter),
            "latest_fiscal_year": _day(periods.fiscal_year),
            "figures": json.dumps(snapshot.figures, allow_nan=False),
            "fundamentals": json.dumps(
                asdict(snapshot.fundamentals), allow_nan=False, default=date.isoformat
            ),
        }
        with self._connection as connection:
            insert_rows(connection, "company_snapshots", [row])

    def newest_snapshots(self, as_of: date | None = None) -> dict[str, CompanySnapshot]:
        """Return the newest snapshot of every ticker.

        Args:
            as_of: Ignore what was downloaded after this day (UTC).
        """
        return self._snapshots("MAX", as_of)

    def earliest_snapshots(self, as_of: date | None = None) -> dict[str, CompanySnapshot]:
        """Return the first snapshot of every ticker; `as_of` as in `newest_snapshots`."""
        return self._snapshots("MIN", as_of)

    def _snapshots(
        self, choice: Literal["MIN", "MAX"], as_of: date | None
    ) -> dict[str, CompanySnapshot]:
        # Beside MIN or MAX, SQLite takes the other columns from the row that has it.
        rows = self._connection.execute(
            f"SELECT *, {choice}(fetched_at) FROM company_snapshots"
            " WHERE :day IS NULL OR substr(fetched_at, 1, 10) <= :day GROUP BY ticker",
            {"day": _day(as_of)},
        )
        return {row["ticker"]: _to_snapshot(row) for row in rows}

    def last_fetches(self) -> dict[str, datetime]:
        """Return when the figures of every ticker were last downloaded."""
        rows = self._connection.execute(
            "SELECT ticker, MAX(fetched_at) AS fetched_at FROM company_snapshots GROUP BY ticker"
        )
        return {row["ticker"]: datetime.fromisoformat(row["fetched_at"]) for row in rows}

    def add_failure(self, ticker: str, failed_at: datetime, reason: str) -> None:
        """Record that a download of a ticker's figures failed."""
        row = {"ticker": ticker, "failed_at": moment_text(failed_at), "reason": reason}
        with self._connection as connection:
            insert_rows(connection, "company_fetch_failures", [row])

    def failures(self) -> dict[str, FetchFailure]:
        """Return the tickers whose last download failed."""
        # Later rows replace earlier ones, so the last failure stays.
        return {
            row["ticker"]: FetchFailure(
                row["ticker"],
                datetime.fromisoformat(row["failed_at"]),
                row["reason"],
                row["failures"],
            )
            for row in self._connection.execute(_FAILURES_SINCE_SUCCESS)
        }

    # Earnings dates

    def add_earnings_dates(
        self,
        dates: Sequence[EarningsDate],
        fetched_at: datetime,
        start: date,
        end: date,
        ticker: str | None = None,
    ) -> None:
        """Add the answer to one fetch of the earnings calendar.

        Args:
            dates: All entries of the answer; there may be none.
            fetched_at: When it was fetched.
            start: First day that was asked for.
            end: Last day that was asked for.
            ticker: The company that was asked for; None for the whole market.
        """
        fetch = {
            "fetched_at": moment_text(fetched_at),
            "ticker": ticker,
            "start_date": _day(start),
            "end_date": _day(end),
        }
        with self._connection as connection:
            fetch_id = insert_rows(connection, "earnings_fetches", [fetch])
            rows = [
                {"fetch_id": fetch_id, **asdict(entry), "date": _day(entry.date)} for entry in dates
            ]
            insert_rows(connection, "earnings_dates", rows)

    def next_earnings(self, ticker: str, day: date) -> EarningsDate | None:
        """Return the first known earnings date of a ticker on or after a day.

        The newest fetch wins: a date counts only if the last fetch that asked for that
        day, for this ticker or for the whole market, still had it.
        """
        row = self._connection.execute(
            _NEXT_EARNINGS, {"ticker": ticker, "day": _day(day)}
        ).fetchone()
        if row is None:
            return None
        values = {field.name: row[field.name] for field in fields(EarningsDate)}
        return EarningsDate(**{**values, "date": date.fromisoformat(row["date"])})

    # News

    def add_news(self, ticker: str, items: Sequence[NewsItem], fetched_at: datetime) -> int:
        """Add the items that are not stored for this ticker yet; return their number."""
        rows = [
            {
                "ticker": ticker,
                **asdict(item),
                "published_at": moment_text(item.published_at),
                "fetched_at": moment_text(fetched_at),
            }
            for item in items
        ]
        before = self._connection.total_changes
        with self._connection as connection:
            insert_rows(connection, "company_news", rows, ignore_existing=True)
        return self._connection.total_changes - before

    def news_count(self, ticker: str) -> int:
        """Return how many news items of a ticker are stored."""
        return self._connection.execute(
            "SELECT COUNT(*) FROM company_news WHERE ticker = ?", (ticker,)
        ).fetchone()[0]

    def news_since(self, ticker: str, start: datetime) -> list[NewsItem]:
        """Return all stored news items of a ticker published from a moment on, newest first."""
        rows = self._connection.execute(
            "SELECT * FROM company_news WHERE ticker = ? AND published_at >= ?"
            " ORDER BY published_at DESC, id DESC",
            (ticker, moment_text(start)),
        )
        return [_to_news_item(row) for row in rows]

    def news(self, ticker: str, limit: int, known_by: datetime | None = None) -> list[NewsItem]:
        """Return the newest stored news items of a ticker, newest first.

        Args:
            ticker: Canonical ticker.
            limit: The most items to return.
            known_by: Ignore what was downloaded after this moment.
        """
        rows = self._connection.execute(
            "SELECT * FROM company_news WHERE ticker = :ticker"
            " AND (:known_by IS NULL OR fetched_at <= :known_by)"
            " ORDER BY published_at DESC, id DESC LIMIT :limit",
            {
                "ticker": ticker,
                "limit": limit,
                "known_by": None if known_by is None else moment_text(known_by),
            },
        )
        return [_to_news_item(row) for row in rows]


def _day(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def _to_day(text: str | None) -> date | None:
    return None if text is None else date.fromisoformat(text)


def _to_news_item(row: Row) -> NewsItem:
    values = {field.name: row[field.name] for field in fields(NewsItem)}
    return NewsItem(**{**values, "published_at": datetime.fromisoformat(row["published_at"])})


def _to_snapshot(row: Row) -> CompanySnapshot:
    document = json.loads(row["fundamentals"])
    return CompanySnapshot(
        ticker=row["ticker"],
        fetched_at=datetime.fromisoformat(row["fetched_at"]),
        periods=ReportingPeriods(
            quarter=_to_day(row["latest_quarter"]),
            fiscal_year=_to_day(row["latest_fiscal_year"]),
        ),
        figures=json.loads(row["figures"]),
        fundamentals=Fundamentals(
            metrics=document["metrics"],
            annual=_to_series(document["annual"]),
            quarterly=_to_series(document["quarterly"]),
            surprises=[
                EarningsSurprise(**{**entry, "period": date.fromisoformat(entry["period"])})
                for entry in document["surprises"]
            ],
        ),
    )


def _to_series(document: dict[str, list[dict]]) -> dict[str, list[SeriesPoint]]:
    return {
        name: [SeriesPoint(date.fromisoformat(point["period"]), point["value"]) for point in points]
        for name, points in document.items()
    }
