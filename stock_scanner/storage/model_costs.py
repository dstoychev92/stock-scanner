"""What the AI models wrote and cost, from the tables that record their answers."""

from dataclasses import dataclass
from datetime import date
from sqlite3 import Connection
from typing import Literal

from stock_scanner.explain.provider import Usage

AnswerTable = Literal["explanations", "checks", "lesson_answers"]


@dataclass(frozen=True)
class DayTotal:
    """What one model wrote on one day (UTC)."""

    day: date
    provider: str
    model: str
    written: int
    failed: int
    usage: Usage
    cost_usd: float


def cost_of_day(connection: Connection, table: AnswerTable, day: date) -> float:
    """Return what all requests of a day (UTC) in one table cost in USD."""
    return connection.execute(
        f"SELECT COALESCE(SUM(cost_usd), 0.0) FROM {table} WHERE substr(created_at, 1, 10) = ?",
        (day.isoformat(),),
    ).fetchone()[0]


def day_totals(connection: Connection, table: AnswerTable) -> list[DayTotal]:
    """Return what was written and spent per day and model, the newest day first.

    Rows for which no model was asked are left out.
    """
    rows = connection.execute(
        "SELECT substr(created_at, 1, 10) AS day, provider, model,"
        " COUNT(*) - COUNT(failure) AS written, COUNT(failure) AS failed,"
        " SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens,"
        " SUM(cost_usd) AS cost_usd"
        f" FROM {table} WHERE provider IS NOT NULL"
        " GROUP BY day, provider, model ORDER BY day DESC, provider, model"
    )
    return [
        DayTotal(
            day=date.fromisoformat(row["day"]),
            provider=row["provider"],
            model=row["model"],
            written=row["written"],
            failed=row["failed"],
            usage=Usage(row["input_tokens"], row["output_tokens"]),
            cost_usd=row["cost_usd"],
        )
        for row in rows
    ]
