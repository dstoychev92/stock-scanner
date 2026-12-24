"""Checks the answer of a model to a check and turns it into what is stored.

As in `stock_scanner/explain/checks.py`, an answer that breaks a rule is refused, never repaired.
"""

from collections.abc import Mapping
from datetime import date
from typing import Any

from stock_scanner.check.inputs import CheckInput
from stock_scanner.check.result import CheckParts, ReactionStatement, Topic, WrittenCheck
from stock_scanner.check.schema import (
    MAX_TOPICS,
    MAX_WATCH_ITEMS,
    MIN_WATCH_ITEMS,
    CheckAnswer,
)
from stock_scanner.config import Settings
from stock_scanner.explain.checks import (
    check_rule,
    check_text,
    news_sources,
    parsed_answer,
    to_explanation,
)


def checked_check(
    answer: Mapping[str, Any], document: CheckInput, settings: Settings
) -> WrittenCheck:
    """Return the check that an answer holds.

    Args:
        answer: The JSON object that the model returned.
        document: The input that it answers.
        settings: Application settings.

    Raises:
        InvalidAnswerError: If the answer breaks a rule.
    """
    parsed = parsed_answer(answer, CheckAnswer)
    explanation = to_explanation(parsed, document.stock, settings)
    _check_topics(parsed)
    _check_reactions(parsed, document)
    _check_watch_list(parsed)
    parts = CheckParts(
        what_happened=[
            Topic(
                title=topic.title,
                text=topic.text,
                sources=news_sources(topic.news_ids, document.stock),
            )
            for topic in parsed.what_happened
        ],
        price_reaction=[
            ReactionStatement(
                text=statement.text,
                sessions=[date.fromisoformat(day) for day in statement.sessions],
            )
            for statement in parsed.price_reaction
        ],
        what_to_watch=parsed.what_to_watch,
    )
    return WrittenCheck(explanation=explanation, parts=parts)


def _check_topics(answer: CheckAnswer) -> None:
    topics = answer.what_happened
    check_rule(len(topics) <= MAX_TOPICS, f"{len(topics)} topics instead of at most {MAX_TOPICS}")
    if answer.news.relevant:
        check_rule(bool(topics), "relevant news without a topic")
    else:
        check_rule(not topics, "a topic without relevant news")
    for number, topic in enumerate(topics):
        check_text(f"what_happened.{number}.title", topic.title)
        check_text(f"what_happened.{number}.text", topic.text)
        check_rule(bool(topic.news_ids), "a topic without a news item")


def _check_reactions(answer: CheckAnswer, document: CheckInput) -> None:
    known = {day.isoformat() for day in document.sessions}
    if answer.news.relevant:
        check_rule(bool(answer.price_reaction), "nothing about the price reaction to the news")
    for number, statement in enumerate(answer.price_reaction):
        check_text(f"price_reaction.{number}.text", statement.text)
        check_rule(
            bool(statement.sessions), "a statement about the price reaction without a session"
        )
        for day in statement.sessions:
            check_rule(day in known, f"the session {day!r}, which has no reaction figures")


def _check_watch_list(answer: CheckAnswer) -> None:
    items = answer.what_to_watch
    check_rule(
        MIN_WATCH_ITEMS <= len(items) <= MAX_WATCH_ITEMS,
        f"{len(items)} things to watch instead of {MIN_WATCH_ITEMS} to {MAX_WATCH_ITEMS}",
    )
    for number, item in enumerate(items):
        check_text(f"what_to_watch.{number}", item)
