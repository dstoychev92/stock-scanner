"""The answer that a model must give when it is asked for lessons.

As in `stock_scanner/explain/schema.py`, the descriptions are part of what the model reads. There
is no place for a number of cases: code takes that from the summary, never from the model.
"""

from typing import Any

from pydantic import Field

from stock_scanner.explain.schema import AnswerPart
from stock_scanner.learning.summary import CategoryKind


class LessonAnswer(AnswerPart):
    """One lesson."""

    category_kind: CategoryKind = Field(description='The "kind" of the category it rests on.')
    category_value: str = Field(description='The "value" of that category, as it stands there.')
    lesson: str = Field(description="One or two sentences: what to weigh differently.")
    why: str = Field(description="One or two sentences: the pattern in the figures behind it.")


class LessonsAnswer(AnswerPart):
    """All lessons; none if the figures show no pattern."""

    lessons: list[LessonAnswer]


def lessons_schema() -> dict[str, Any]:
    """Return the JSON schema of `LessonsAnswer`."""
    return LessonsAnswer.model_json_schema()
