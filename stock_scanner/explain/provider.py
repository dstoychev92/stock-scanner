"""The interface every writer of explanations implements, and its kinds of errors."""

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class Usage:
    """The tokens of one or more requests."""

    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        """Return the tokens of both."""
        return Usage(
            self.input_tokens + other.input_tokens, self.output_tokens + other.output_tokens
        )


NO_USAGE = Usage()


@dataclass(frozen=True)
class ExplanationRequest:
    """What a model is asked.

    Attributes:
        system_prompt: The instructions.
        document: The input document of one stock, as JSON text.
        answer_schema: The JSON schema of the answer.
        model: Id of the model that is to answer.
    """

    system_prompt: str
    document: str
    answer_schema: dict[str, Any]
    model: str


@dataclass(frozen=True)
class ModelReply:
    """An answer as it came, not checked yet.

    Attributes:
        answer: The JSON object of the answer.
        usage: What the request used.
        model: Id of the model that answered.
    """

    answer: dict[str, Any]
    usage: Usage
    model: str


class ExplanationError(Exception):
    """A request brought no usable explanation.

    A refused or unusable answer is billed like any other, so the error carries what it used.
    """

    def __init__(self, message: str, usage: Usage = NO_USAGE, model: str | None = None) -> None:
        """Keep the reason, the tokens used, and the id of the model if one answered."""
        super().__init__(message)
        self.usage = usage
        self.model = model


class ModelKeyError(ExplanationError):
    """The key is missing or refused, so no request can succeed."""


class BadRequestError(ExplanationError):
    """The service does not accept the request. That is a mistake in this application."""


class ModelUnavailableError(ExplanationError):
    """A rate limit, a server error or no connection, also after retries."""


class ModelRefusalError(ExplanationError):
    """The model declined to answer for this stock."""


class InvalidAnswerError(ExplanationError):
    """The answer is incomplete or breaks a rule. `may_retry` says if asking again can help."""

    def __init__(
        self,
        message: str,
        usage: Usage = NO_USAGE,
        model: str | None = None,
        *,
        may_retry: bool = True,
    ) -> None:
        """Keep what `ExplanationError` does, and whether to ask again."""
        super().__init__(message, usage, model)
        self.may_retry = may_retry


class ExplanationModel(Protocol):
    """Something that writes explanations."""

    def explain(self, request: ExplanationRequest) -> ModelReply:
        """Answer one request.

        Raises:
            ExplanationError: One of its kinds above.
        """
        ...
