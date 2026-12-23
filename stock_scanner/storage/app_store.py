"""The application's own records in SQLite. Append-only: nothing is updated or deleted.

Unlike the price cache, this file cannot be rebuilt by downloading again.
"""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

from stock_scanner.market_conditions import MarketDay
from stock_scanner.rating import TimingVariant
from stock_scanner.scan import ExcludedStock, ScanCounts, ScanResult, ScanRow, StockRating
from stock_scanner.storage.sqlite import open_database

# The rules for changing these steps are in `open_database`.
_MIGRATIONS = [
    """
CREATE TABLE scan_runs (
    id INTEGER PRIMARY KEY,
    scan_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    preset TEXT NOT NULL,
    members INTEGER NOT NULL,
    eligible INTEGER NOT NULL,
    excluded_by_reason TEXT NOT NULL,
    market TEXT NOT NULL,
    change_sessions INTEGER NOT NULL
);

CREATE INDEX scan_runs_by_date ON scan_runs (scan_date);

CREATE TABLE scan_results (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES scan_runs (id),
    ticker TEXT NOT NULL,
    name TEXT NOT NULL,
    sector TEXT NOT NULL,
    close REAL,
    eligible INTEGER NOT NULL,
    exclusion_reasons TEXT NOT NULL,
    all_groups_timing REAL,
    all_groups_buy REAL,
    all_groups_timing_only INTEGER,
    all_groups_timing_change REAL,
    all_groups_buy_change REAL,
    best_entry_timing REAL,
    best_entry_buy REAL,
    best_entry_timing_only INTEGER,
    best_entry_timing_change REAL,
    best_entry_buy_change REAL,
    group_scores TEXT,
    signals TEXT,
    details TEXT,
    UNIQUE (run_id, ticker)
);
""",
    # The parts of the timing ratings. Rows stored before this step have none.
    """
ALTER TABLE scan_results ADD COLUMN all_groups_contributions TEXT;
ALTER TABLE scan_results ADD COLUMN all_groups_entry_group TEXT;
ALTER TABLE scan_results ADD COLUMN best_entry_contributions TEXT;
ALTER TABLE scan_results ADD COLUMN best_entry_entry_group TEXT;
""",
]


@dataclass(frozen=True)
class ScanRun:
    """One stored scan without its stocks."""

    id: int
    scan_date: date
    created_at: datetime
    preset: str
    counts: ScanCounts
    market: MarketDay
    change_sessions: int


class AppStore:
    """Adds and reads the application's records."""

    def __init__(self, path: Path) -> None:
        """Open the database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_database(path, _MIGRATIONS)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    def save_scan(self, result: ScanResult) -> int:
        """Add a scan as a new run, also if its date was scanned before. Returns the run id."""
        run = {
            "scan_date": result.scan_date.isoformat(),
            "created_at": result.created_at.isoformat(),
            "preset": result.preset,
            "members": result.counts.members,
            "eligible": result.counts.eligible,
            "excluded_by_reason": _to_json(result.counts.excluded_by_reason),
            "market": _to_json(asdict(result.market)),
            "change_sessions": result.change_sessions,
        }
        with self._connection as connection:
            run_id = int(_insert(connection, "scan_runs", [run]) or 0)
            _insert(
                connection,
                "scan_results",
                [
                    {"run_id": run_id, **columns}
                    for columns in (
                        *map(_row_columns, result.rows),
                        *map(_excluded_columns, result.excluded),
                    )
                ],
            )
        return run_id

    def scan_runs(self) -> list[ScanRun]:
        """Return all runs, oldest first."""
        rows = self._connection.execute("SELECT * FROM scan_runs ORDER BY id")
        return [_to_run(row) for row in rows]

    def latest_scan(self) -> ScanResult | None:
        """Return the scan that was added last; None if there is none."""
        return self._load("SELECT * FROM scan_runs ORDER BY id DESC LIMIT 1", ())

    def scan_for_date(self, scan_date: date) -> ScanResult | None:
        """Return the newest scan of a date; None if there is none."""
        return self._load(
            "SELECT * FROM scan_runs WHERE scan_date = ? ORDER BY id DESC LIMIT 1",
            (scan_date.isoformat(),),
        )

    def _load(self, query: str, parameters: tuple[str, ...]) -> ScanResult | None:
        row = self._connection.execute(query, parameters).fetchone()
        if row is None:
            return None
        run = _to_run(row)
        # They were added in the order of the result.
        stocks = self._connection.execute(
            "SELECT * FROM scan_results WHERE run_id = ? ORDER BY id", (run.id,)
        ).fetchall()
        return ScanResult(
            scan_date=run.scan_date,
            created_at=run.created_at,
            preset=run.preset,
            counts=run.counts,
            market=run.market,
            change_sessions=run.change_sessions,
            rows=[_to_scan_row(stock) for stock in stocks if stock["eligible"]],
            excluded=[_to_excluded(stock) for stock in stocks if not stock["eligible"]],
        )


def _insert(
    connection: sqlite3.Connection, table: str, rows: Sequence[dict[str, object]]
) -> int | None:
    """Insert rows given as column values and return the id of the last one."""
    row_id = None
    for row in rows:
        names = ", ".join(row)
        places = ", ".join(f":{name}" for name in row)
        cursor = connection.execute(f"INSERT INTO {table} ({names}) VALUES ({places})", row)
        row_id = cursor.lastrowid
    return row_id


def _to_json(value: object) -> str:
    return json.dumps(value, allow_nan=False)


def _row_columns(row: ScanRow) -> dict[str, object]:
    ratings = {
        f"{variant}_{name}": value
        for variant, rating in row.ratings.items()
        for name, value in _rating_columns(rating).items()
    }
    return {
        "ticker": row.ticker,
        "name": row.name,
        "sector": row.sector,
        "close": row.close,
        "eligible": True,
        "exclusion_reasons": _to_json([]),
        **ratings,
        "group_scores": _to_json(row.group_scores),
        "signals": _to_json(row.signals),
        "details": _to_json(row.details),
    }


def _rating_columns(rating: StockRating) -> dict[str, object]:
    return {**asdict(rating), "contributions": _to_json(rating.contributions)}


def _excluded_columns(stock: ExcludedStock) -> dict[str, object]:
    return {
        "ticker": stock.ticker,
        "name": stock.name,
        "sector": stock.sector,
        "close": stock.close,
        "eligible": False,
        "exclusion_reasons": _to_json(stock.reasons),
    }


def _to_run(row: sqlite3.Row) -> ScanRun:
    return ScanRun(
        id=row["id"],
        scan_date=date.fromisoformat(row["scan_date"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        preset=row["preset"],
        counts=ScanCounts(
            members=row["members"],
            eligible=row["eligible"],
            excluded_by_reason=json.loads(row["excluded_by_reason"]),
        ),
        market=MarketDay(**json.loads(row["market"])),
        change_sessions=row["change_sessions"],
    )


def _to_scan_row(row: sqlite3.Row) -> ScanRow:
    return ScanRow(
        ticker=row["ticker"],
        name=row["name"],
        sector=row["sector"],
        close=row["close"],
        ratings={str(variant): _to_rating(row, variant) for variant in TimingVariant},
        group_scores=json.loads(row["group_scores"]),
        signals=json.loads(row["signals"]),
        details=json.loads(row["details"]),
    )


def _to_rating(row: sqlite3.Row, variant: TimingVariant) -> StockRating:
    contributions = row[f"{variant}_contributions"]
    return StockRating(
        timing=row[f"{variant}_timing"],
        buy=row[f"{variant}_buy"],
        timing_only=bool(row[f"{variant}_timing_only"]),
        timing_change=row[f"{variant}_timing_change"],
        buy_change=row[f"{variant}_buy_change"],
        contributions=None if contributions is None else json.loads(contributions),
        entry_group=row[f"{variant}_entry_group"],
    )


def _to_excluded(row: sqlite3.Row) -> ExcludedStock:
    return ExcludedStock(
        ticker=row["ticker"],
        name=row["name"],
        sector=row["sector"],
        close=row["close"],
        reasons=json.loads(row["exclusion_reasons"]),
    )
