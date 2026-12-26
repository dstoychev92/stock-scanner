"""Lessons for the writer of the explanations: their checks, their versions and their flags. Pure.

A lesson rests on one category of the summary. Its number of cases is always that of the category.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from stock_scanner.config import LearningSettings
from stock_scanner.explain.checks import check_rule, check_text, parsed_answer
from stock_scanner.explain.guidance import GivenLesson
from stock_scanner.learning.lesson_schema import LessonAnswer, LessonsAnswer
from stock_scanner.learning.summary import CategoryFigures, CategoryKind, LearningSummary


class LessonAction(StrEnum):
    """What made a new version of the lessons."""

    APPROVED = "approved"
    REMOVED = "removed"


@dataclass(frozen=True)
class LessonProposal:
    """A lesson with the figures of its category at the time.

    Attributes:
        kind: What the category is about.
        value: Which one it is.
        value_name: That in words.
        text: What to weigh differently, addressed to the writer of the explanations.
        why: The pattern behind it, in the words of the model.
        cases: Number of scored outlooks in the category, taken from the summary.
        true_share: Share of them that came true.
        mean_probability: The mean of the probabilities that were stated.
        gap: The first less the second, without rounding errors.
        is_sample: Whether code wrote it as a stand-in, and no AI model.
    """

    kind: CategoryKind
    value: str
    value_name: str
    text: str
    why: str
    cases: int
    true_share: float | None
    mean_probability: float | None
    gap: float
    is_sample: bool = False

    @property
    def fewest_cases(self) -> int:
        """The number of cases that it rests on."""
        return self.cases


@dataclass(frozen=True)
class ApprovedLesson:
    """A lesson that the user approved. `id` is that of its proposal."""

    id: int
    approved_at: datetime
    lesson: LessonProposal


@dataclass(frozen=True)
class LessonsVersion:
    """One version of the lessons, made by one change.

    Attributes:
        version: Its number, from 1 on. Version 0 has no lesson.
        created_at: When the user decided.
        action: Whether a lesson was approved or removed.
        proposal_id: Which one.
        lessons: All lessons in effect from then on, the oldest first.
    """

    version: int
    created_at: datetime
    action: LessonAction
    proposal_id: int
    lessons: tuple[ApprovedLesson, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class LessonFlag:
    """How the category of an approved lesson does at a later review.

    Attributes:
        lesson_id: Id of the lesson.
        cases: Scored outlooks in the category by now; 0 if the summary does not have it.
        true_share: Share of them that came true; None without a case, like the next.
        mean_probability: The mean of the probabilities that were stated.
        needs_review: Whether the pattern no longer holds (`pattern_is_gone`).
    """

    lesson_id: int
    cases: int
    true_share: float | None
    mean_probability: float | None
    needs_review: bool


def checked_lessons(
    answer: Mapping[str, Any], summary: LearningSummary, settings: LearningSettings
) -> list[LessonProposal]:
    """Return the lessons that an answer holds, with the figures of the summary.

    Args:
        answer: The JSON object that the model returned.
        summary: The summary that it was given.
        settings: How many lessons there can be, and how long they are.

    Raises:
        InvalidAnswerError: If the answer breaks a rule, for example with a lesson for a category
            that the summary does not have.
    """
    parsed = parsed_answer(answer, LessonsAnswer)
    check_rule(
        len(parsed.lessons) <= settings.max_lessons,
        f"{len(parsed.lessons)} lessons instead of at most {settings.max_lessons}",
    )
    return [
        _checked_lesson(number, lesson, summary, settings)
        for number, lesson in enumerate(parsed.lessons)
    ]


def _checked_lesson(
    number: int, answer: LessonAnswer, summary: LearningSummary, settings: LearningSettings
) -> LessonProposal:
    for name, text in (("lesson", answer.lesson), ("why", answer.why)):
        place = f"lessons.{number}.{name}"
        check_text(place, text)
        check_rule(
            len(text) <= settings.max_lesson_characters,
            f"{place} has more than {settings.max_lesson_characters} characters",
        )
    category = summary.category(answer.category_kind, answer.category_value)
    check_rule(
        category is not None,
        f"a lesson for {answer.category_kind.value} {answer.category_value!r}, "
        "which is not in the summary",
    )
    return proposal_for(category, answer.lesson, answer.why)


def proposal_for(
    category: CategoryFigures, text: str, why: str, *, is_sample: bool = False
) -> LessonProposal:
    """Return a lesson with the figures of its category."""
    return LessonProposal(
        kind=category.kind,
        value=category.value,
        value_name=category.name,
        text=text,
        why=why,
        cases=category.cases,
        true_share=category.true_share,
        mean_probability=category.mean_probability,
        gap=category.gap,
        is_sample=is_sample,
    )


def can_be_approved(lesson: LessonProposal, settings: LearningSettings) -> bool:
    """Return whether a lesson may be approved: it is no sample and rests on enough cases."""
    return not lesson.is_sample and lesson.cases >= settings.min_cases


def pattern_is_gone(
    lesson: LessonProposal, now: CategoryFigures | None, settings: LearningSettings
) -> bool:
    """Return whether the pattern behind a lesson no longer holds.

    It is gone if the outlooks of its category, at least `[learning] min_cases` of them, came true
    more often than stated when the lesson was proposed and no longer do, or the other way round.
    """
    if now is None or now.cases < settings.min_cases or not lesson.gap:
        return False
    return now.gap * lesson.gap <= 0


def lesson_flag(
    approved: ApprovedLesson, summary: LearningSummary, settings: LearningSettings
) -> LessonFlag:
    """Return how the category of an approved lesson does in a summary."""
    now = summary.category(approved.lesson.kind, approved.lesson.value)
    return LessonFlag(
        lesson_id=approved.id,
        cases=0 if now is None else now.cases,
        true_share=None if now is None else now.true_share,
        mean_probability=None if now is None else now.mean_probability,
        needs_review=pattern_is_gone(approved.lesson, now, settings),
    )


def version_with(
    newest: LessonsVersion | None, proposal_id: int, lesson: LessonProposal, moment: datetime
) -> LessonsVersion:
    """Return the version that approving a lesson makes of the newest one."""
    before = () if newest is None else newest.lessons
    return LessonsVersion(
        version=1 if newest is None else newest.version + 1,
        created_at=moment,
        action=LessonAction.APPROVED,
        proposal_id=proposal_id,
        lessons=(*before, ApprovedLesson(proposal_id, moment, lesson)),
    )


def version_without(newest: LessonsVersion, lesson_id: int, moment: datetime) -> LessonsVersion:
    """Return the version that removing a lesson makes of the newest one."""
    return LessonsVersion(
        version=newest.version + 1,
        created_at=moment,
        action=LessonAction.REMOVED,
        proposal_id=lesson_id,
        lessons=tuple(entry for entry in newest.lessons if entry.id != lesson_id),
    )


def given_lessons(lessons: Sequence[ApprovedLesson]) -> tuple[GivenLesson, ...]:
    """Return lessons as the writer of an explanation is given them."""
    return tuple(
        GivenLesson(entry.lesson.text, entry.lesson.cases, entry.approved_at.date())
        for entry in lessons
    )
