"""Reviews, proposals, decisions and versions of weights and lessons in the application's database.

Append-only like the other logs, and the database refuses changes. It also refuses to approve what
is not actionable, and a version of the weights or lessons without an approved proposal.
"""

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from pathlib import Path
from sqlite3 import Connection, Row

from pydantic import TypeAdapter

from stock_scanner.config import LearningSettings
from stock_scanner.explain.provider import Usage
from stock_scanner.learning.lessons import (
    ApprovedLesson,
    LessonAction,
    LessonProposal,
    LessonsVersion,
)
from stock_scanner.learning.proposals import (
    Decision,
    DecisionKind,
    Proposal,
    ProposalKind,
    StoredProposal,
    is_actionable,
)
from stock_scanner.learning.review import Review
from stock_scanner.learning.weights import WeightAction, WeightProposal, WeightsVersion
from stock_scanner.storage.app_store import open_app_database
from stock_scanner.storage.model_costs import DayTotal, cost_of_day, day_totals
from stock_scanner.storage.sqlite import insert_rows, moment_text
from stock_scanner.strategies import Strategy

_REVIEW = TypeAdapter(Review)
_CONTENTS: dict[ProposalKind, TypeAdapter] = {
    ProposalKind.WEIGHT: TypeAdapter(WeightProposal),
    ProposalKind.LESSON: TypeAdapter(LessonProposal),
}
_LESSONS = TypeAdapter(tuple[ApprovedLesson, ...])

_PROPOSALS = (
    "SELECT p.*, d.decision, d.decided_at FROM learning_proposals p"
    " LEFT JOIN learning_decisions d ON d.proposal_id = p.id"
)


@dataclass(frozen=True)
class LessonAnswerRecord:
    """One request for lessons, whether it brought any or failed.

    Attributes:
        created_at: When it was made.
        provider: Who was asked.
        model: Id of the model that was asked for.
        effort: How much it was asked to think.
        answered_by: Id of the model that answered; None without any answer.
        prompt_version: Version of the instructions.
        input_document: What it was given.
        answer: The checked lessons; None after a failure.
        failure: Why there are none; None if there are.
        attempts: Number of answers asked for.
        usage: The tokens of all attempts.
        cost_usd: What they cost.
    """

    created_at: datetime
    provider: str
    model: str
    effort: str
    answered_by: str | None
    prompt_version: str
    input_document: str
    answer: Sequence[LessonProposal] | None
    failure: str | None
    attempts: int
    usage: Usage
    cost_usd: float


class LearningStore:
    """Adds and reads what was learned and what the user decided."""

    def __init__(self, path: Path) -> None:
        """Open the application's database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_app_database(path)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    # Reviews and proposals

    def add_review(
        self,
        review: Review,
        proposals: Iterable[Proposal],
        outdated: Iterable[int],
        settings: LearningSettings,
    ) -> Review:
        """Add a review with its proposals and end the earlier ones that it found outdated.

        Whether a proposal is actionable is decided here, from its figures. All or nothing is
        stored. Returns the review with its id.
        """
        with self._connection as connection:
            row = {
                "reviewed_at": moment_text(review.reviewed_at),
                "document": _REVIEW.dump_json(review, exclude={"id"}).decode(),
            }
            review_id = insert_rows(connection, "learning_reviews", [row])
            insert_rows(
                connection,
                "learning_proposals",
                [_proposal_columns(review_id, proposal, settings) for proposal in proposals],
            )
            insert_rows(
                connection,
                "learning_decisions",
                [
                    _decision_columns(number, DecisionKind.OUTDATED, review.reviewed_at, review_id)
                    for number in outdated
                ],
            )
        return replace(review, id=review_id)

    def newest_review(self) -> Review | None:
        """Return the review that was added last; None if there is none."""
        row = self._connection.execute(
            "SELECT id, document FROM learning_reviews ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return (
            None if row is None else replace(_REVIEW.validate_json(row["document"]), id=row["id"])
        )

    def newest_counted_review_time(self) -> datetime | None:
        """Return when the last review with a live case was made; None if there is none.

        `first_day` in the stored review is the date of its oldest case.
        """
        text = self._connection.execute(
            "SELECT reviewed_at FROM learning_reviews"
            " WHERE json_extract(document, '$.first_day') IS NOT NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return None if text is None else datetime.fromisoformat(text["reviewed_at"])

    def proposal(self, proposal_id: int) -> StoredProposal | None:
        """Return a proposal by its id; None if there is none."""
        row = self._connection.execute(f"{_PROPOSALS} WHERE p.id = ?", (proposal_id,)).fetchone()
        return None if row is None else _to_proposal(row)

    def proposals_of(self, review_id: int) -> list[StoredProposal]:
        """Return the proposals of a review, in their order."""
        rows = self._connection.execute(
            f"{_PROPOSALS} WHERE p.review_id = ? ORDER BY p.id", (review_id,)
        )
        return [_to_proposal(row) for row in rows]

    def open_proposals(self) -> list[StoredProposal]:
        """Return the proposals without a decision, also those that cannot be approved."""
        rows = self._connection.execute(f"{_PROPOSALS} WHERE d.id IS NULL ORDER BY p.id")
        return [_to_proposal(row) for row in rows]

    def waiting_count(self) -> int:
        """Return how many proposals the user can decide about."""
        return self._connection.execute(
            "SELECT COUNT(*) FROM learning_proposals p WHERE actionable AND NOT EXISTS"
            " (SELECT 1 FROM learning_decisions d WHERE d.proposal_id = p.id)"
        ).fetchone()[0]

    # What the user decided. Each is one transaction, so a decision and its version belong together.

    def reject(self, proposal_id: int, moment: datetime) -> None:
        """Store that the user rejected a proposal.

        Raises:
            sqlite3.IntegrityError: If there is a decision about it already.
        """
        with self._connection as connection:
            _decide(connection, proposal_id, DecisionKind.REJECTED, moment)

    def approve_weight(self, proposal_id: int, version: WeightsVersion) -> None:
        """Store that the user approved a weight, and the version that this makes.

        Raises:
            sqlite3.IntegrityError: If it is not actionable or decided already, or if there is such
                a version by now.
        """
        with self._connection as connection:
            _decide(connection, proposal_id, DecisionKind.APPROVED, version.created_at)
            insert_rows(connection, "weight_versions", [_weights_columns(version)])

    def approve_lesson(self, proposal_id: int, version: LessonsVersion) -> None:
        """Store that the user approved a lesson; as `approve_weight`."""
        with self._connection as connection:
            _decide(connection, proposal_id, DecisionKind.APPROVED, version.created_at)
            insert_rows(connection, "lesson_versions", [_lessons_columns(version)])

    def add_weights(self, version: WeightsVersion) -> None:
        """Store a version that takes back an approved change."""
        with self._connection as connection:
            insert_rows(connection, "weight_versions", [_weights_columns(version)])

    def add_lessons(self, version: LessonsVersion) -> None:
        """Store a version without a removed lesson."""
        with self._connection as connection:
            insert_rows(connection, "lesson_versions", [_lessons_columns(version)])

    # Versions

    def newest_weights(self) -> WeightsVersion | None:
        """Return the version of the weights in effect; None for version 0."""
        row = self._connection.execute(
            "SELECT * FROM weight_versions ORDER BY version DESC LIMIT 1"
        ).fetchone()
        return None if row is None else _to_weights(row)

    def weights_versions(self) -> list[WeightsVersion]:
        """Return all versions of the weights, the newest first."""
        rows = self._connection.execute("SELECT * FROM weight_versions ORDER BY version DESC")
        return [_to_weights(row) for row in rows]

    def newest_lessons(self) -> LessonsVersion | None:
        """Return the version of the lessons in effect; None for version 0."""
        row = self._connection.execute(
            "SELECT * FROM lesson_versions ORDER BY version DESC LIMIT 1"
        ).fetchone()
        return None if row is None else _to_lessons(row)

    def lessons_versions(self) -> list[LessonsVersion]:
        """Return all versions of the lessons, the newest first."""
        rows = self._connection.execute("SELECT * FROM lesson_versions ORDER BY version DESC")
        return [_to_lessons(row) for row in rows]

    # Requests to a model

    def add_answer(self, record: LessonAnswerRecord) -> None:
        """Add a request for lessons with its cost."""
        columns = asdict(record)
        usage, document = columns.pop("usage"), columns.pop("input_document")
        answer = None if record.answer is None else json.dumps(columns["answer"], allow_nan=False)
        row = {
            **columns,
            **usage,
            "created_at": moment_text(record.created_at),
            "input": document,
            "answer": answer,
        }
        with self._connection as connection:
            insert_rows(connection, "lesson_answers", [row])

    def cost_of_day(self, day: date) -> float:
        """Return what all requests for lessons of a day (UTC) cost in USD."""
        return cost_of_day(self._connection, "lesson_answers", day)

    def day_totals(self) -> list[DayTotal]:
        """Return what was asked and spent per day and model, the newest day first."""
        return day_totals(self._connection, "lesson_answers")


def _decide(connection: Connection, proposal_id: int, kind: DecisionKind, moment: datetime) -> None:
    insert_rows(
        connection, "learning_decisions", [_decision_columns(proposal_id, kind, moment, None)]
    )


def _decision_columns(
    proposal_id: int, kind: DecisionKind, moment: datetime, review_id: int | None
) -> dict[str, object]:
    return {
        "proposal_id": proposal_id,
        "decided_at": moment_text(moment),
        "decision": kind,
        "review_id": review_id,
    }


def _proposal_columns(
    review_id: int, proposal: Proposal, settings: LearningSettings
) -> dict[str, object]:
    is_lesson = isinstance(proposal, LessonProposal)
    kind = ProposalKind.LESSON if is_lesson else ProposalKind.WEIGHT
    return {
        "review_id": review_id,
        "kind": kind,
        "actionable": is_actionable(proposal, settings),
        "is_sample": is_lesson and proposal.is_sample,
        "fewest_cases": proposal.fewest_cases,
        "document": _CONTENTS[kind].dump_json(proposal).decode(),
    }


def _weights_columns(version: WeightsVersion) -> dict[str, object]:
    return {
        **asdict(version),
        "created_at": moment_text(version.created_at),
        "weights": json.dumps(version.weights, allow_nan=False),
    }


def _lessons_columns(version: LessonsVersion) -> dict[str, object]:
    return {
        "version": version.version,
        "created_at": moment_text(version.created_at),
        "action": version.action,
        "proposal_id": version.proposal_id,
        "lessons": _LESSONS.dump_json(version.lessons).decode(),
    }


def _to_proposal(row: Row) -> StoredProposal:
    return StoredProposal(
        id=row["id"],
        review_id=row["review_id"],
        actionable=bool(row["actionable"]),
        content=_CONTENTS[ProposalKind(row["kind"])].validate_json(row["document"]),
        decision=None
        if row["decision"] is None
        else Decision(DecisionKind(row["decision"]), datetime.fromisoformat(row["decided_at"])),
    )


def _to_weights(row: Row) -> WeightsVersion:
    return WeightsVersion(
        version=row["version"],
        created_at=datetime.fromisoformat(row["created_at"]),
        action=WeightAction(row["action"]),
        proposal_id=row["proposal_id"],
        undoes=row["undoes"],
        strategy=Strategy(row["strategy"]),
        part=row["part"],
        old_weight=row["old_weight"],
        new_weight=row["new_weight"],
        weights={
            Strategy(strategy): weights for strategy, weights in json.loads(row["weights"]).items()
        },
    )


def _to_lessons(row: Row) -> LessonsVersion:
    return LessonsVersion(
        version=row["version"],
        created_at=datetime.fromisoformat(row["created_at"]),
        action=LessonAction(row["action"]),
        proposal_id=row["proposal_id"],
        lessons=_LESSONS.validate_json(row["lessons"]),
    )
