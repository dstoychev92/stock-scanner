"""Checks on demand in the application's database. Append-only: the database refuses changes.

Failures are kept too, because a request without a usable answer also costs money.
"""

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from sqlite3 import Row

from stock_scanner.check.result import StockCheck, WrittenCheck
from stock_scanner.explain.provider import NO_USAGE, Usage
from stock_scanner.storage.app_store import open_app_database
from stock_scanner.storage.explanation_store import ExplanationKey, ExplanationSummary, to_summaries
from stock_scanner.storage.model_costs import DayTotal, cost_of_day, day_totals
from stock_scanner.storage.sqlite import insert_rows, moment_text


@dataclass(frozen=True)
class CheckRecord:
    """One check.

    Attributes:
        created_at: When it was made.
        check: What code found out.
        key: Which model was asked about which input; its scan date is the as-of date. None if
            no model was asked, because the stock has no rating.
        answered_by: Id of the model that answered; None without any answer.
        input_document: The document that the model was given; None if none was asked.
        answer: The checked answer; None after a failure or if no model was asked.
        failure: Why there is no answer although a model was asked.
        attempts: Number of answers asked for.
        usage: The tokens of all attempts.
        cost_usd: What they cost.
        id: Its number in the store; None before it is stored. It is not compared.
    """

    created_at: datetime
    check: StockCheck
    key: ExplanationKey | None = None
    answered_by: str | None = None
    input_document: str | None = None
    answer: WrittenCheck | None = None
    failure: str | None = None
    attempts: int = 0
    usage: Usage = NO_USAGE
    cost_usd: float = 0.0
    id: int | None = field(default=None, compare=False)


class CheckStore:
    """Adds and reads checks."""

    def __init__(self, path: Path) -> None:
        """Open the application's database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_app_database(path)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    def add(self, record: CheckRecord) -> int:
        """Add a check, whatever is stored for the stock already. Returns its id."""
        key = {} if record.key is None else asdict(record.key)
        key.pop("scan_date", None)
        row = {
            **key,
            "ticker": record.check.ticker,
            "as_of": record.check.as_of.isoformat(),
            "created_at": moment_text(record.created_at),
            "result": record.check.model_dump_json(),
            "answered_by": record.answered_by,
            "input": record.input_document,
            "answer": None if record.answer is None else record.answer.model_dump_json(),
            "failure": record.failure,
            "attempts": record.attempts,
            **asdict(record.usage),
            "cost_usd": record.cost_usd,
        }
        with self._connection as connection:
            return int(insert_rows(connection, "checks", [row]) or 0)

    def reusable(self, key: ExplanationKey) -> CheckRecord | None:
        """Return the newest written check with this key; None if there is none."""
        return self._newest(
            "ticker = :ticker AND as_of = :scan_date AND provider = :provider"
            " AND model = :model AND effort = :effort AND prompt_version = :prompt_version"
            " AND fingerprint = :fingerprint AND answer IS NOT NULL",
            {**asdict(key), "scan_date": key.scan_date.isoformat()},
        )

    def newest_check(self, ticker: str) -> CheckRecord | None:
        """Return the newest check of a stock that did not fail; None if there is none."""
        return self._newest("ticker = :ticker AND failure IS NULL", {"ticker": ticker})

    def newest_record(self, ticker: str) -> CheckRecord | None:
        """Return the newest check of a stock, a failed one included."""
        return self._newest("ticker = :ticker", {"ticker": ticker})

    def newest_written(self, ticker: str, since: date) -> CheckRecord | None:
        """Return the check of a stock written last, as of a day or later; None if there is none."""
        return self._newest(
            "ticker = :ticker AND as_of >= :day AND answer IS NOT NULL",
            {"ticker": ticker, "day": since.isoformat()},
        )

    def newest_failure(self, ticker: str, since: date) -> CheckRecord | None:
        """Return the newest failed try for a stock, as of a day or later; None without any."""
        return self._newest(
            "ticker = :ticker AND as_of >= :day AND failure IS NOT NULL",
            {"ticker": ticker, "day": since.isoformat()},
        )

    def summaries(self, since: date) -> dict[str, ExplanationSummary]:
        """Return the summary of the texts of all checks as of a day or later, by ticker.

        Per stock that of the check written last, or of the newest failure if none was written.
        Checks without a rating asked for no text and are left out. One query, which does not
        load the documents.
        """
        rows = self._connection.execute(
            "SELECT ticker, provider, created_at, failure IS NOT NULL AS failed,"
            " json_extract(answer, '$.explanation.news_adjustment.points') AS points"
            " FROM checks WHERE as_of >= ? AND provider IS NOT NULL ORDER BY failed DESC, id",
            (since.isoformat(),),
        )
        return to_summaries(rows)

    def cost_of_day(self, day: date) -> float:
        """Return what all requests of a day (UTC) cost in USD."""
        return cost_of_day(self._connection, "checks", day)

    def day_totals(self) -> list[DayTotal]:
        """Return what was written and spent per day and model, the newest day first."""
        return day_totals(self._connection, "checks")

    def _newest(self, condition: str, values: dict[str, object]) -> CheckRecord | None:
        row = self._connection.execute(
            f"SELECT * FROM checks WHERE {condition} ORDER BY id DESC LIMIT 1", values
        ).fetchone()
        return None if row is None else _to_record(row)


def _to_record(row: Row) -> CheckRecord:
    key = None
    if row["provider"] is not None:
        key = ExplanationKey(
            ticker=row["ticker"],
            scan_date=date.fromisoformat(row["as_of"]),
            provider=row["provider"],
            model=row["model"],
            effort=row["effort"],
            prompt_version=row["prompt_version"],
            fingerprint=row["fingerprint"],
        )
    answer = row["answer"]
    return CheckRecord(
        created_at=datetime.fromisoformat(row["created_at"]),
        check=StockCheck.model_validate_json(row["result"]),
        key=key,
        answered_by=row["answered_by"],
        input_document=row["input"],
        answer=None if answer is None else WrittenCheck.model_validate_json(answer),
        failure=row["failure"],
        attempts=row["attempts"],
        usage=Usage(row["input_tokens"], row["output_tokens"]),
        cost_usd=row["cost_usd"],
        id=row["id"],
    )
