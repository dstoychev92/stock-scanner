"""The fitted models of the chance of gain in the application's database.

Append-only, and the database refuses changes: a stored rating names the model it comes from.
"""

from dataclasses import replace
from datetime import date
from pathlib import Path
from sqlite3 import Row

from pydantic import TypeAdapter

from stock_scanner.chance.fit import ChanceModel
from stock_scanner.storage.app_store import open_app_database
from stock_scanner.storage.sqlite import insert_rows, moment_text

_DOCUMENT = TypeAdapter(ChanceModel)


class ChanceStore:
    """Adds and reads models."""

    def __init__(self, path: Path) -> None:
        """Open the application's database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_app_database(path)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    def add(self, model: ChanceModel) -> ChanceModel:
        """Add a model and return it with its id."""
        row = {
            "fitted_at": moment_text(model.fitted_at),
            "as_of": model.as_of.isoformat(),
            "preset": model.preset,
            "version": model.version,
            "document": _DOCUMENT.dump_json(model, exclude={"id"}).decode(),
        }
        with self._connection as connection:
            return replace(model, id=insert_rows(connection, "chance_models", [row]))

    def newest(self, preset: str | None = None) -> ChanceModel | None:
        """Return the model that was added last, for a preset or for any; None if there is none."""
        return _to_model(
            self._connection.execute(
                "SELECT id, document FROM chance_models WHERE :preset IS NULL OR preset = :preset"
                " ORDER BY id DESC LIMIT 1",
                {"preset": preset},
            ).fetchone()
        )

    def models(self, preset: str) -> list[ChanceModel]:
        """Return every model of a preset, the newest first: the history of the check."""
        rows = self._connection.execute(
            "SELECT id, document FROM chance_models WHERE preset = ? ORDER BY id DESC", (preset,)
        )
        return [_to_model(row) for row in rows]

    def as_of_dates(self) -> dict[int, date]:
        """Return by id the newest date that each model was fitted to."""
        rows = self._connection.execute("SELECT id, as_of FROM chance_models")
        return {row["id"]: date.fromisoformat(row["as_of"]) for row in rows}

    def model(self, model_id: int) -> ChanceModel | None:
        """Return a model by its id; None if there is none."""
        return _to_model(
            self._connection.execute(
                "SELECT id, document FROM chance_models WHERE id = ?", (model_id,)
            ).fetchone()
        )


def _to_model(row: Row | None) -> ChanceModel | None:
    if row is None:
        return None
    return replace(_DOCUMENT.validate_json(row["document"]), id=row["id"])
