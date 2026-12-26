"""Written explanations in the application's database. Append-only: nothing is changed.

Failures are kept too, because a request without a usable answer also costs money.
"""

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from sqlite3 import Row

from stock_scanner.explain.explanation import Explanation, ExplanationState
from stock_scanner.explain.provider import Usage
from stock_scanner.storage.app_store import open_app_database
from stock_scanner.storage.model_costs import DayTotal, cost_of_day, day_totals
from stock_scanner.storage.sqlite import insert_rows, moment_text


@dataclass(frozen=True)
class ExplanationKey:
    """What makes two explanations interchangeable.

    Attributes:
        ticker: Canonical ticker.
        scan_date: Date of the scan that is explained.
        provider: Who was asked: `sample` or `anthropic`.
        model: Id of the model that was asked for.
        effort: How much the model was asked to think; `none` for the sample model.
        prompt_version: Version of the instructions.
        fingerprint: Fingerprint of the input document.
    """

    ticker: str
    scan_date: date
    provider: str
    model: str
    effort: str
    prompt_version: str
    fingerprint: str


@dataclass(frozen=True)
class ExplanationRecord:
    """The outcome of asking for one explanation.

    Attributes:
        key: Which stock, model and input it is about.
        created_at: When it was asked for.
        answered_by: Id of the model that answered; None without any answer.
        input_document: The document that the model was given.
        explanation: The checked explanation; None after a failure.
        failure: Why there is none; None if there is one.
        attempts: Number of answers asked for.
        usage: The tokens of all attempts.
        cost_usd: What they cost.
        id: Its number in the store; None before it is stored. It is not compared.
    """

    key: ExplanationKey
    created_at: datetime
    answered_by: str | None
    input_document: str
    explanation: Explanation | None
    failure: str | None
    attempts: int
    usage: Usage
    cost_usd: float
    id: int | None = field(default=None, compare=False)


@dataclass(frozen=True)
class ExplanationSummary:
    """What a list of stocks says about the explanation of one.

    Attributes:
        state: `written` if there is any explanation, else `failed`.
        provider: Who wrote it, or was asked for it.
        points: The news adjustment; None after a failure.
        created_at: When it was asked for.
    """

    state: ExplanationState
    provider: str
    points: int | None
    created_at: datetime


class ExplanationStore:
    """Adds and reads written explanations."""

    def __init__(self, path: Path) -> None:
        """Open the application's database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_app_database(path)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    def add(self, record: ExplanationRecord) -> None:
        """Add a record, whatever is stored for the stock already."""
        explanation = record.explanation
        row = {
            **asdict(record.key),
            "scan_date": record.key.scan_date.isoformat(),
            "created_at": moment_text(record.created_at),
            "answered_by": record.answered_by,
            "input": record.input_document,
            "explanation": None if explanation is None else explanation.model_dump_json(),
            "failure": record.failure,
            "attempts": record.attempts,
            **asdict(record.usage),
            "cost_usd": record.cost_usd,
        }
        with self._connection as connection:
            insert_rows(connection, "explanations", [row])

    def reusable(self, key: ExplanationKey) -> ExplanationRecord | None:
        """Return the newest explanation with this key; None if there is none."""
        return self._newest(
            "ticker = :ticker AND scan_date = :scan_date AND provider = :provider"
            " AND model = :model AND effort = :effort AND prompt_version = :prompt_version"
            " AND fingerprint = :fingerprint AND failure IS NULL",
            {**asdict(key), "scan_date": key.scan_date.isoformat()},
        )

    def newest_explanation(self, ticker: str, scan_date: date) -> ExplanationRecord | None:
        """Return the newest explanation of a stock for a scan date, by whichever model."""
        return self._newest(
            "ticker = :ticker AND scan_date = :day AND failure IS NULL",
            {"ticker": ticker, "day": scan_date.isoformat()},
        )

    def adjustments(self, ticker: str) -> dict[date, int]:
        """Return the points of the news in the newest written explanation of each scan date."""
        rows = self._connection.execute(
            "SELECT scan_date, json_extract(explanation, '$.news_adjustment.points') AS points"
            " FROM explanations WHERE ticker = ? AND explanation IS NOT NULL ORDER BY id",
            (ticker,),
        )
        return {date.fromisoformat(row["scan_date"]): row["points"] for row in rows}

    def newest_record(self, ticker: str, scan_date: date) -> ExplanationRecord | None:
        """Return the newest record of a stock for a scan date, a failure included."""
        return self._newest(
            "ticker = :ticker AND scan_date = :day",
            {"ticker": ticker, "day": scan_date.isoformat()},
        )

    def summaries(self, scan_date: date) -> dict[str, ExplanationSummary]:
        """Return the summary of every stock with a record for a scan date, by ticker.

        Like the stock itself shows it: the newest explanation, or the newest failure of a
        stock without any. One query, which does not load the documents.
        """
        rows = self._connection.execute(
            "SELECT ticker, provider, created_at, failure IS NOT NULL AS failed,"
            " json_extract(explanation, '$.news_adjustment.points') AS points"
            " FROM explanations WHERE scan_date = ? ORDER BY failed DESC, id",
            (scan_date.isoformat(),),
        )
        return to_summaries(rows)

    def cost_of_day(self, day: date) -> float:
        """Return what all requests of a day (UTC) cost in USD."""
        return cost_of_day(self._connection, "explanations", day)

    def day_totals(self) -> list[DayTotal]:
        """Return what was written and spent per day and model, the newest day first."""
        return day_totals(self._connection, "explanations")

    def _newest(self, condition: str, values: dict[str, object]) -> ExplanationRecord | None:
        row = self._connection.execute(
            f"SELECT * FROM explanations WHERE {condition} ORDER BY id DESC LIMIT 1", values
        ).fetchone()
        return None if row is None else _to_record(row)


def to_summaries(rows: Iterable[Row]) -> dict[str, ExplanationSummary]:
    """Return the summary by ticker; of several rows of a stock, the last one stays."""
    return {
        row["ticker"]: ExplanationSummary(
            ExplanationState.FAILED if row["failed"] else ExplanationState.WRITTEN,
            row["provider"],
            row["points"],
            datetime.fromisoformat(row["created_at"]),
        )
        for row in rows
    }


def _to_record(row: Row) -> ExplanationRecord:
    document = row["explanation"]
    return ExplanationRecord(
        key=ExplanationKey(
            ticker=row["ticker"],
            scan_date=date.fromisoformat(row["scan_date"]),
            provider=row["provider"],
            model=row["model"],
            effort=row["effort"],
            prompt_version=row["prompt_version"],
            fingerprint=row["fingerprint"],
        ),
        created_at=datetime.fromisoformat(row["created_at"]),
        answered_by=row["answered_by"],
        input_document=row["input"],
        explanation=None if document is None else Explanation.model_validate_json(document),
        failure=row["failure"],
        attempts=row["attempts"],
        usage=Usage(row["input_tokens"], row["output_tokens"]),
        cost_usd=row["cost_usd"],
        id=row["id"],
    )
