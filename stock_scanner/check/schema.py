"""The answer that a model must give for a check: an explanation and three more parts.

As in `stock_scanner/explain/schema.py`, the descriptions are part of what the model reads.
"""

from typing import Any

from pydantic import Field

from stock_scanner.explain.schema import Answer, AnswerPart

MAX_TOPICS = 6
MIN_WATCH_ITEMS = 1
MAX_WATCH_ITEMS = 5


class TopicAnswer(AnswerPart):
    """One topic of the news and the ids of the news items that it is about."""

    title: str = Field(description="A few words.")
    text: str = Field(description="One or two sentences.")
    news_ids: list[str]


class ReactionAnswer(AnswerPart):
    """One statement about how the price reacted, and the news sessions that it is about."""

    text: str
    sessions: list[str] = Field(description='Dates from "reactions", as they stand there.')


class CheckAnswer(Answer):
    """The check of one stock."""

    what_happened: list[TopicAnswer]
    price_reaction: list[ReactionAnswer]
    what_to_watch: list[str]


def check_schema() -> dict[str, Any]:
    """Return the JSON schema of `CheckAnswer`."""
    return CheckAnswer.model_json_schema()
