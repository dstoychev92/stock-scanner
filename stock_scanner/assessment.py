"""Which written text about a stock is shown beside a scan.

Two steps write about a stock: the daily run explains the top stocks of its scan, and a check on
demand explains any stock. For a scan the text that was written last counts, among the explanations
of its date and the checks as of that date or later. A failed try counts only if nothing was
written. Who wrote it makes no difference: a newer sample goes before an older text of an AI model,
because the settings chose the sample in between, and every display marks it.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import TypeVar

from stock_scanner.config import Settings
from stock_scanner.explain.explanation import Explanation, ExplanationState
from stock_scanner.history.entry import LogSource
from stock_scanner.storage.check_store import CheckStore
from stock_scanner.storage.explanation_store import ExplanationStore, ExplanationSummary

Candidate = TypeVar("Candidate")


@dataclass(frozen=True)
class Assessment:
    """What was written about a stock, or the reason why a try failed.

    Attributes:
        source: What made the app write it.
        as_of: The date of the prices that it is about.
        created_at: When it was asked for.
        provider: Who was asked.
        model: Id of the model that was asked for.
        answered_by: Id of the model that answered; None without any answer.
        explanation: The text; None after a failure.
        failure: Why there is none; None if there is one.
    """

    source: LogSource
    as_of: date
    created_at: datetime
    provider: str
    model: str
    answered_by: str | None
    explanation: Explanation | None
    failure: str | None


def newest_assessment(
    ticker: str, scan_date: date, explanations: ExplanationStore, checks: CheckStore
) -> Assessment | None:
    """Return the assessment to show for a stock of a scan; None if nobody was asked for one.

    Args:
        ticker: Canonical ticker.
        scan_date: The date of the scan.
        explanations: Holds the explanations of the daily runs.
        checks: Holds the checks on demand.
    """
    candidates = []
    explained = explanations.newest_explanation(ticker, scan_date) or explanations.newest_record(
        ticker, scan_date
    )
    if explained is not None:
        candidates.append(
            Assessment(
                source=LogSource.DAILY_RUN,
                as_of=explained.key.scan_date,
                created_at=explained.created_at,
                provider=explained.key.provider,
                model=explained.key.model,
                answered_by=explained.answered_by,
                explanation=explained.explanation,
                failure=explained.failure,
            )
        )
    checked = checks.newest_written(ticker, scan_date) or checks.newest_failure(ticker, scan_date)
    if checked is not None and checked.key is not None:
        candidates.append(
            Assessment(
                source=LogSource.CHECK_ON_DEMAND,
                as_of=checked.check.as_of,
                created_at=checked.created_at,
                provider=checked.key.provider,
                model=checked.key.model,
                answered_by=checked.answered_by,
                explanation=None if checked.answer is None else checked.answer.explanation,
                failure=checked.failure,
            )
        )
    return _preferred(candidates, lambda entry: (entry.explanation is not None, entry.created_at))


def assessment_summaries(
    scan_date: date, explanations: ExplanationStore, checks: CheckStore
) -> dict[str, ExplanationSummary]:
    """Return for every stock with an assessment what a list says about it, by ticker.

    It is that of the assessment which `newest_assessment` returns.
    """
    sources = [explanations.summaries(scan_date), checks.summaries(scan_date)]
    return {
        ticker: _preferred(
            [summaries[ticker] for summaries in sources if ticker in summaries],
            lambda entry: (entry.state == ExplanationState.WRITTEN, entry.created_at),
        )
        for ticker in dict.fromkeys(ticker for summaries in sources for ticker in summaries)
    }


def can_be_written(settings: Settings, *, is_rated: bool) -> bool:
    """Return whether a check can write an assessment of a stock of a scan.

    No model is asked about a stock without a rating, and none while writing is switched off.
    """
    return is_rated and settings.explain.provider != "off"


def _preferred(
    candidates: Iterable[Candidate], order: Callable[[Candidate], tuple[bool, datetime]]
) -> Candidate | None:
    """Return the candidate to show: a written one before a failure, then the newest."""
    return max(candidates, key=order, default=None)
