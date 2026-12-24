"""Asks a model once, and again after an unusable answer. Shared by explanations and checks."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from stock_scanner.explain.provider import (
    NO_USAGE,
    ExplanationError,
    ExplanationRequest,
    InvalidAnswerError,
    Usage,
)
from stock_scanner.explain.selection import SelectedModel

logger = logging.getLogger(__name__)

Content = TypeVar("Content")


@dataclass(frozen=True)
class Reply(Generic[Content]):
    """What came of asking a model.

    Attributes:
        content: The checked answer; None after a failure.
        error: Why there is none; None if there is one.
        answered_by: Id of the model that answered; None without any answer.
        attempts: Number of answers asked for.
        usage: The tokens of all attempts.
    """

    content: Content | None
    error: ExplanationError | None
    answered_by: str | None
    attempts: int
    usage: Usage


def ask_model(
    model: SelectedModel,
    request: ExplanationRequest,
    check: Callable[[Mapping[str, Any]], Content],
    attempts: int,
    ticker: str,
) -> Reply[Content]:
    """Ask a model until an answer passes the checks or asking again cannot help.

    Args:
        model: Who is asked.
        request: What it is asked.
        check: Turns an answer into what is stored, or raises `InvalidAnswerError`.
        attempts: The most answers to ask for.
        ticker: The stock, for the log.
    """
    usage, answered_by = NO_USAGE, None
    content: Content | None = None
    error: ExplanationError | None = None
    attempt = 0
    while attempt < attempts:
        attempt += 1
        error = None
        try:
            reply = model.writer.explain(request)
            usage, answered_by = usage + reply.usage, reply.model
            content = check(reply.answer)
            break
        except ExplanationError as problem:
            error = problem
            usage += problem.usage
            answered_by = problem.model or answered_by
            if not (isinstance(problem, InvalidAnswerError) and problem.may_retry):
                break
            logger.warning("%s: unusable answer %d, %s", ticker, attempt, problem)
    return Reply(content, error, answered_by, attempt, usage)
