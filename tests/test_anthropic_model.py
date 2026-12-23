"""The Claude adapter with a fake client. Nothing here reaches the network."""

import json
import logging
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2 as httpx
import pytest
from anthropic.types import Message

from stock_scanner.config import Settings
from stock_scanner.explain.anthropic_model import AnthropicModel, make_client
from stock_scanner.explain.provider import (
    BadRequestError,
    ExplanationError,
    ExplanationRequest,
    InvalidAnswerError,
    ModelKeyError,
    ModelRefusalError,
    ModelUnavailableError,
    Usage,
)
from stock_scanner.explain.schema import answer_schema

KEY = "fake-key-that-must-stay-secret"
REQUEST = ExplanationRequest("the instructions", '{"ticker":"AAA"}', answer_schema(), "claude-x")
HTTP_REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def message(
    stop_reason: str = "end_turn",
    texts: tuple[str, ...] = ('{"a": 1}',),
    details: dict[str, Any] | None = None,
) -> Message:
    answered = Message.model_validate(
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-x-dated",
            "content": [
                {"type": "thinking", "thinking": "", "signature": "s"},
                *({"type": "text", "text": text} for text in texts),
            ],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "stop_details": details,
            "usage": {"input_tokens": 1200, "output_tokens": 340},
        }
    )
    # The SDK sets it from a header of the response.
    answered._request_id = "req_123"
    return answered


class FakeClient:
    """Stands in for `anthropic.Anthropic`: one prepared message or error."""

    def __init__(self, outcome: Message | Exception) -> None:
        self.api_key = KEY
        self.calls: list[dict[str, object]] = []
        self._outcome = outcome
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **arguments: object) -> Message:
        self.calls.append(arguments)
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


def adapter(outcome: Message | Exception, settings: Settings) -> tuple[AnthropicModel, FakeClient]:
    client = FakeClient(outcome)
    return AnthropicModel(client, settings.explain), client  # type: ignore[arg-type]


def test_the_request(settings: Settings) -> None:
    model, client = adapter(message(), settings)
    reply = model.explain(REQUEST)
    assert client.calls == [
        {
            "model": "claude-x",
            "max_tokens": 16000,
            "system": "the instructions",
            "messages": [{"role": "user", "content": '{"ticker":"AAA"}'}],
            "output_config": {
                "effort": "medium",
                "format": {"type": "json_schema", "schema": answer_schema()},
            },
        }
    ]
    assert reply.answer == {"a": 1}
    assert reply.usage == Usage(1200, 340)
    assert reply.model == "claude-x-dated"


def test_the_last_text_holds_the_answer(settings: Settings) -> None:
    model, _ = adapter(message(texts=("First I look.", '{"b": 2}')), settings)
    assert model.explain(REQUEST).answer == {"b": 2}


@pytest.mark.parametrize(
    ("outcome", "kind", "text", "may_retry"),
    [
        (message("refusal", ()), ModelRefusalError, "category unknown", None),
        (message("max_tokens"), InvalidAnswerError, "max_output_tokens", False),
        (message("schema_enforcement_failed"), InvalidAnswerError, "form of the answer", True),
        (message("model_context_window_exceeded"), InvalidAnswerError, "ended early", False),
        (message("pause_turn"), InvalidAnswerError, "pause_turn", False),
        (message("tool_use"), InvalidAnswerError, "tool_use", False),
        (message("stop_sequence"), InvalidAnswerError, "stop_sequence", False),
        (message(texts=('{"a": ',)), InvalidAnswerError, "not a JSON object", True),
        (message(texts=("[1]",)), InvalidAnswerError, "not a JSON object", True),
        (message(texts=()), InvalidAnswerError, "not a JSON object", True),
    ],
)
def test_answers_that_cannot_be_used(
    settings: Settings,
    outcome: Message,
    kind: type[ExplanationError],
    text: str,
    may_retry: bool | None,
) -> None:
    model, _ = adapter(outcome, settings)
    with pytest.raises(kind, match=text) as caught:
        model.explain(REQUEST)
    # A useless answer is billed too.
    assert caught.value.usage == Usage(1200, 340)
    assert caught.value.model == "claude-x-dated"
    assert getattr(caught.value, "may_retry", None) == may_retry


def test_the_category_of_a_refusal(settings: Settings) -> None:
    details = {"type": "refusal", "category": "cyber", "explanation": None}
    model, _ = adapter(message("refusal", (), details), settings)
    with pytest.raises(ModelRefusalError, match="category cyber"):
        model.explain(REQUEST)


def status_error(kind: type[anthropic.APIStatusError], status: int) -> anthropic.APIStatusError:
    text = f"Problem with {KEY}"
    return kind(text, response=httpx.Response(status, request=HTTP_REQUEST), body=None)


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (status_error(anthropic.AuthenticationError, 401), ModelKeyError),
        (status_error(anthropic.PermissionDeniedError, 403), ModelKeyError),
        (status_error(anthropic.RateLimitError, 429), ModelUnavailableError),
        (status_error(anthropic.BadRequestError, 400), BadRequestError),
        (status_error(anthropic.NotFoundError, 404), BadRequestError),
        (status_error(anthropic.APIStatusError, 402), BadRequestError),
        (status_error(anthropic.InternalServerError, 500), ModelUnavailableError),
        (status_error(anthropic.InternalServerError, 529), ModelUnavailableError),
        (anthropic.APIConnectionError(request=HTTP_REQUEST), ModelUnavailableError),
        (anthropic.APITimeoutError(request=HTTP_REQUEST), ModelUnavailableError),
        (
            anthropic.APIResponseValidationError(httpx.Response(200, request=HTTP_REQUEST), None),
            ModelUnavailableError,
        ),
    ],
)
def test_errors_of_the_sdk(
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    kind: type[ExplanationError],
) -> None:
    caplog.set_level(logging.DEBUG)
    model, _ = adapter(error, settings)
    with pytest.raises(kind) as caught:
        model.explain(REQUEST)
    assert type(caught.value) is kind
    assert caught.value.usage == Usage()
    assert caught.value.__suppress_context__
    assert KEY not in str(caught.value)
    assert KEY not in caplog.text


def test_the_log_has_neither_key_nor_document(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    model, _ = adapter(message(), settings)
    model.explain(REQUEST)
    assert "req_123" in caplog.text
    for secret in (KEY, "the instructions", '"ticker"', json.dumps({"a": 1})):
        assert secret not in caplog.text


def test_the_client_has_the_key_and_the_retries(settings: Settings) -> None:
    client = make_client(KEY, settings.explain)
    assert (client.api_key, client.max_retries) == (KEY, 2)
