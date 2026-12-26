"""The user's purchases and sales, in a database file of their own.

Nothing here can be computed or downloaded again, so it does not share a file with what the app
computes. Unlike the records in `app_store.py` it is not append-only: the user can correct and
delete what was typed in. Numbers are stored as text, exactly as typed.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from sqlite3 import Row

from stock_scanner.portfolio.money import plain_number
from stock_scanner.portfolio.snapshot import PurchaseSnapshot
from stock_scanner.portfolio.transactions import Transaction, TransactionDraft, TransactionKind
from stock_scanner.storage.sqlite import insert_rows, moment_text, open_database

# The rules for changing these steps are in `open_database`. AUTOINCREMENT: the id of a deleted
# transaction is never given to another one.
_MIGRATIONS = [
    """
CREATE TABLE transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('buy', 'sell')),
    date TEXT NOT NULL,
    price TEXT NOT NULL,
    shares TEXT NOT NULL,
    fees TEXT NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    changed_at TEXT NOT NULL
);

CREATE INDEX transactions_by_ticker ON transactions (ticker, date);

CREATE TABLE purchase_snapshots (
    transaction_id INTEGER PRIMARY KEY REFERENCES transactions (id),
    version INTEGER NOT NULL,
    document TEXT NOT NULL
);
""",
    # What the user decided about a split of the price cache; without a row, the default counts.
    """
CREATE TABLE split_decisions (
    ticker TEXT NOT NULL,
    date TEXT NOT NULL,
    applied INTEGER NOT NULL CHECK (applied IN (0, 1)),
    changed_at TEXT NOT NULL,
    PRIMARY KEY (ticker, date)
) WITHOUT ROWID;
""",
]


class PortfolioStore:
    """Adds, changes, deletes and reads transactions. It checks nothing: see `record.py`."""

    def __init__(self, path: Path) -> None:
        """Open the database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_database(path, _MIGRATIONS)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    @contextmanager
    def alone(self) -> Iterator[None]:
        """Keep others from writing while the block reads, decides and writes.

        All that it writes is stored at its end, or nothing if it fails.
        """
        with self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            yield

    def transactions(self, ticker: str | None = None) -> list[Transaction]:
        """Return the transactions of a stock, or all of them, by date and then by id."""
        rows = self._connection.execute(
            "SELECT * FROM transactions WHERE :ticker IS NULL OR ticker = :ticker"
            " ORDER BY date, id",
            {"ticker": ticker},
        )
        return [_to_transaction(row) for row in rows]

    def transaction(self, transaction_id: int) -> Transaction | None:
        """Return one transaction; None if there is none with this id."""
        row = self._connection.execute(
            "SELECT * FROM transactions WHERE id = ?", (transaction_id,)
        ).fetchone()
        return None if row is None else _to_transaction(row)

    def snapshots(self, ticker: str | None = None) -> dict[int, PurchaseSnapshot]:
        """Return the snapshots of the purchases of a stock, or all, by the id of the purchase."""
        rows = self._connection.execute(
            "SELECT s.transaction_id, s.document FROM purchase_snapshots s"
            " JOIN transactions t ON t.id = s.transaction_id"
            " WHERE :ticker IS NULL OR t.ticker = :ticker",
            {"ticker": ticker},
        )
        return {
            row["transaction_id"]: PurchaseSnapshot.model_validate_json(row["document"])
            for row in rows
        }

    def split_decisions(self, ticker: str) -> dict[date, bool]:
        """Return whether the user wants splits of a stock applied, by the day of the split."""
        rows = self._connection.execute(
            "SELECT date, applied FROM split_decisions WHERE ticker = ?", (ticker,)
        )
        return {date.fromisoformat(row["date"]): bool(row["applied"]) for row in rows}

    # Writing: only inside `alone`

    def decide_split(self, ticker: str, day: date, applied: bool, moment: datetime) -> None:
        """Store whether a split is applied, in place of an earlier decision."""
        self._connection.execute(
            "INSERT INTO split_decisions (ticker, date, applied, changed_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (ticker, date) DO UPDATE"
            " SET applied = excluded.applied, changed_at = excluded.changed_at",
            (ticker, day.isoformat(), int(applied), moment_text(moment)),
        )

    def add(
        self, draft: TransactionDraft, moment: datetime, snapshot: PurchaseSnapshot | None
    ) -> int:
        """Add a transaction, and the snapshot of a purchase. Returns its id."""
        row = {
            "ticker": draft.ticker,
            "kind": draft.kind,
            **_typed_columns(draft),
            "created_at": moment_text(moment),
            "changed_at": moment_text(moment),
        }
        transaction_id = int(insert_rows(self._connection, "transactions", [row]) or 0)
        if snapshot is not None:
            document = {
                "transaction_id": transaction_id,
                "version": snapshot.version,
                "document": snapshot.model_dump_json(),
            }
            insert_rows(self._connection, "purchase_snapshots", [document])
        return transaction_id

    def change(self, transaction_id: int, draft: TransactionDraft, moment: datetime) -> None:
        """Replace what was typed in. Ticker, kind and snapshot stay."""
        self._connection.execute(
            "UPDATE transactions SET date = :date, price = :price, shares = :shares,"
            " fees = :fees, note = :note, changed_at = :changed_at WHERE id = :id",
            {**_typed_columns(draft), "changed_at": moment_text(moment), "id": transaction_id},
        )

    def delete(self, transaction_id: int) -> None:
        """Delete a transaction and its snapshot for good."""
        self._connection.execute(
            "DELETE FROM purchase_snapshots WHERE transaction_id = ?", (transaction_id,)
        )
        self._connection.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))


def _typed_columns(draft: TransactionDraft) -> dict[str, object]:
    return {
        "date": draft.day.isoformat(),
        "price": plain_number(draft.price),
        "shares": plain_number(draft.shares),
        "fees": plain_number(draft.fees),
        "note": draft.note,
    }


def _to_transaction(row: Row) -> Transaction:
    return Transaction(
        id=row["id"],
        ticker=row["ticker"],
        kind=TransactionKind(row["kind"]),
        day=date.fromisoformat(row["date"]),
        price=Decimal(row["price"]),
        shares=Decimal(row["shares"]),
        fees=Decimal(row["fees"]),
        note=row["note"],
        created_at=datetime.fromisoformat(row["created_at"]),
        changed_at=datetime.fromisoformat(row["changed_at"]),
    )
