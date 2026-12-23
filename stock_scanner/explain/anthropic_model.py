"""Explanations by a Claude model. The only code that uses the `anthropic` SDK.

Not used yet, on purpose: two features of the API that could make it cheaper or more robust,
prompt caching and the server-side fallback to another model after a refusal. Neither can be
tried without real calls.
"""

import json
import logging
from typing import Any

import anthropic
from anthropic.types import Message

from stock_scanner.config import ExplainSettings
from stock_scanner.explain.provider import (
    BadRequestError,
    ExplanationError,
    ExplanationRequest,
    InvalidAnswerError,
    ModelKeyError,
    ModelRefusalError,
    ModelReply,
    ModelUnavailableError,
    Usage,
)

logger = logging.getLogger(__name__)

_FIRST_SERVER_ERROR = 500


def make_client(key: str, settings: ExplainSettings) -> anthropic.Anthropic:
    """Create the SDK's client. It repeats requests by itself after a temporary error."""
    return anthropic.Anthropic(api_key=key, max_retries=settings.max_retries)


class AnthropicModel:
    """Sends one request per explanation to the Messages API."""

    def __init__(self, client: anthropic.Anthropic, settings: ExplainSettings) -> None:
        """Use a client made by `make_client`, or a fake one in tests."""
        self._client = client
        self._settings = settings

    def explain(self, request: ExplanationRequest) -> ModelReply:
        """Ask the model of the request; see `ExplanationModel.explain`."""
        try:
            message = self._client.messages.create(
                model=request.model,
                max_tokens=self._settings.max_output_tokens,
                system=request.system_prompt,
                messages=[{"role": "user", "content": request.document}],
                output_config={
                    "effort": self._settings.effort,
                    "format": {"type": "json_schema", "schema": request.answer_schema},
                },
            )
        except anthropic.APIError as error:
            translated = self._translated(error)
            logger.error("Request to %s failed: %s", request.model, translated)
            # Without its cause, whose text and request are not ours to log.
            raise translated from None
        usage = Usage(message.usage.input_tokens, message.usage.output_tokens)
        logger.info(
            "Request %s: %s stopped with %s, %d tokens in, %d out",
            message._request_id,
            message.model,
            message.stop_reason,
            usage.input_tokens,
            usage.output_tokens,
        )
        return ModelReply(_answer(message, usage), usage, message.model)

    def _translated(self, error: anthropic.APIError) -> ExplanationError:
        """Return the application's error for one of the SDK, the most specific kinds first."""
        match error:
            case anthropic.AuthenticationError():
                return ModelKeyError("the Claude API does not accept the key (ANTHROPIC_API_KEY)")
            case anthropic.PermissionDeniedError():
                return ModelKeyError(
                    "the key (ANTHROPIC_API_KEY) has no permission for this request"
                )
            case anthropic.RateLimitError():
                return ModelUnavailableError("the Claude API answered: too many requests")
            case anthropic.BadRequestError():
                return BadRequestError(self._without_key(f"the Claude API answered: {error}"))
            case anthropic.APIStatusError() if error.status_code < _FIRST_SERVER_ERROR:
                # For example an unknown model or a problem with the payment.
                return BadRequestError(self._without_key(f"the Claude API answered: {error}"))
            case anthropic.APIStatusError():
                return ModelUnavailableError(
                    f"the Claude API has a problem (status {error.status_code})"
                )
            case anthropic.APIConnectionError():
                return ModelUnavailableError("no connection to the Claude API")
            case _:
                return ModelUnavailableError("the Claude API gave an unreadable answer")

    def _without_key(self, text: str) -> str:
        key = self._client.api_key
        return text.replace(key, "<key>") if key else text


def _answer(message: Message, usage: Usage) -> dict[str, Any]:
    """Return the JSON object in a complete answer. The content of any other is not read."""
    match message.stop_reason:
        case "end_turn":
            pass
        case "refusal":
            details = message.stop_details
            category = None if details is None else details.category
            raise ModelRefusalError(
                f"the model declined to answer (category {category or 'unknown'})",
                usage,
                message.model,
            )
        case "schema_enforcement_failed":
            raise InvalidAnswerError(
                "the model did not keep to the form of the answer", usage, message.model
            )
        case "max_tokens":
            raise InvalidAnswerError(
                "the answer was cut off at [explain] max_output_tokens",
                usage,
                message.model,
                may_retry=False,
            )
        case other:
            raise InvalidAnswerError(
                f"the answer ended early ({other})", usage, message.model, may_retry=False
            )
    texts = [block.text for block in message.content if block.type == "text"]
    try:
        # The last text block holds the JSON.
        answer = json.loads(texts[-1]) if texts else None
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        raise InvalidAnswerError("the answer is not a JSON object", usage, message.model)
    return answer
