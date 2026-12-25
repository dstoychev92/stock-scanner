"""The tests of the plans in the application's database, stored with the backtest of their run.

Append-only, and the database refuses changes.
"""

from collections.abc import Mapping
from pathlib import Path

from pydantic import TypeAdapter

from stock_scanner.plans.backtest import PlanBacktest
from stock_scanner.storage.app_store import open_app_database
from stock_scanner.storage.sqlite import insert_rows
from stock_scanner.strategies import Strategy

_DOCUMENT = TypeAdapter(PlanBacktest)


class PlanStore:
    """Adds and reads tests of plans."""

    def __init__(self, path: Path) -> None:
        """Open the application's database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_app_database(path)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    def add(self, backtest_run_id: int, tests: Mapping[Strategy, PlanBacktest]) -> None:
        """Store the tests of some strategies with a stored backtest, all or none of them."""
        rows = [
            {
                "backtest_run_id": backtest_run_id,
                "strategy": strategy,
                "document": _DOCUMENT.dump_json(test).decode(),
            }
            for strategy, test in tests.items()
        ]
        with self._connection as connection:
            insert_rows(connection, "plan_tests", rows)

    def tests_of(self, backtest_run_id: int) -> dict[Strategy, PlanBacktest]:
        """Return the tests stored with a backtest by strategy; empty if it has none."""
        rows = self._connection.execute(
            "SELECT strategy, document FROM plan_tests WHERE backtest_run_id = ? ORDER BY id",
            (backtest_run_id,),
        )
        return {Strategy(row["strategy"]): _DOCUMENT.validate_json(row["document"]) for row in rows}
