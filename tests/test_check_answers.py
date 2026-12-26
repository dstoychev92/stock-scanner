"""The answer of a check: its form, its rules, its instructions and the two writers."""

import hashlib
import json
from datetime import date
from typing import Any

import pytest

from stock_scanner.check.answers import checked_check
from stock_scanner.check.inputs import CheckInput
from stock_scanner.check.prompt import CHECK_PROMPT_VERSION, check_prompt
from stock_scanner.check.run import check_stock
from stock_scanner.check.schema import check_schema
from stock_scanner.config import Settings
from stock_scanner.explain.inputs import StockInput
from stock_scanner.explain.prompt import GUIDANCE, INPUT_PARTS, RULES, system_prompt
from stock_scanner.explain.provider import InvalidAnswerError
from stock_scanner.explain.sample import SampleModel
from stock_scanner.explain.schema import answer_schema
from stock_scanner.explain.selection import SelectedModel, make_explanation_model
from stock_scanner.explain.texts import SAMPLE_MARKER
from tests.check_helpers import FRIDAY_EVENING, GOOD_CHECK, STORY, THURSDAY, CheckWorld
from tests.test_anthropic_model import adapter, message

PINNED_PROMPT = ("4", "41e4da1449f904b7f61bab7df7a64a12b1c4371c25041a03a363aa97a0a63343")


@pytest.fixture
def document() -> CheckInput:
    stock = StockInput(
        ticker="AAA",
        text="{}",
        fingerprint="f",
        news={"N1": STORY},
        base_rates={},
        invalidation=None,
        ratings={},
    )
    return CheckInput(stock, frozenset([THURSDAY]))


def test_a_good_answer(document: CheckInput, settings: Settings) -> None:
    written = checked_check(GOOD_CHECK, document, settings)
    [topic] = written.parts.what_happened
    assert (topic.title, topic.sources[0].headline) == ("Order", "Headline 1")
    assert written.parts.price_reaction[0].sessions == [date(2024, 6, 13)]
    assert written.parts.what_to_watch == ["The next report."]
    assert written.explanation.why_now == GOOD_CHECK["why_now"]


NO_NEWS = {"relevant": False, "summary": "Nothing.", "claims": []}
NO_ADJUSTMENT = {"points": 0, "reason": "Nothing.", "news_id": None, "news_kind": "none"}


def test_an_answer_without_relevant_news(document: CheckInput, settings: Settings) -> None:
    answer = {
        **GOOD_CHECK,
        "news": NO_NEWS,
        "news_adjustment": NO_ADJUSTMENT,
        "what_happened": [],
        "price_reaction": [],
    }
    assert checked_check(answer, document, settings).parts.what_happened == []


def topic(**changes: object) -> dict[str, Any]:
    return {**GOOD_CHECK["what_happened"][0], **changes}


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"what_happened": [topic(news_ids=["N2"])]}, "'N2', which is not in the input"),
        ({"what_happened": [topic(news_ids=[])]}, "a topic without a news item"),
        ({"what_happened": [topic(title=" ")]}, "what_happened.0.title is empty"),
        ({"what_happened": [topic(text="")]}, "what_happened.0.text is empty"),
        ({"what_happened": []}, "relevant news without a topic"),
        ({"what_happened": [topic()] * 7}, "7 topics instead of at most 6"),
        (
            {"news": NO_NEWS, "news_adjustment": NO_ADJUSTMENT},
            "a topic without relevant news",
        ),
        (
            {"price_reaction": [{"text": "Up.", "sessions": ["2024-06-14"]}]},
            "'2024-06-14', which has no reaction figures",
        ),
        ({"price_reaction": [{"text": "Up.", "sessions": ["soon"]}]}, "'soon'"),
        ({"price_reaction": [{"text": "Up.", "sessions": []}]}, "without a session"),
        ({"price_reaction": [{"text": "", "sessions": ["2024-06-13"]}]}, "text is empty"),
        ({"price_reaction": []}, "nothing about the price reaction"),
        ({"what_to_watch": []}, "0 things to watch"),
        ({"what_to_watch": ["x"] * 6}, "6 things to watch"),
        ({"what_to_watch": [" "]}, "what_to_watch.0 is empty"),
        # Rules of every explanation.
        ({"why_now": ""}, "why_now is empty"),
        ({"risks": []}, "risk"),
        ({"price_target": 5}, "wrong form"),
    ],
)
def test_refused_answers(
    document: CheckInput, settings: Settings, changes: dict[str, Any], problem: str
) -> None:
    with pytest.raises(InvalidAnswerError, match=problem):
        checked_check({**GOOD_CHECK, **changes}, document, settings)


def test_the_schema_extends_that_of_an_explanation() -> None:
    schema, explanation = check_schema(), answer_schema()
    new = {"what_happened", "price_reaction", "what_to_watch"}
    assert set(schema["properties"]) == set(explanation["properties"]) | new
    for part in (schema, *schema["$defs"].values()):
        if part["type"] == "object":
            assert part["additionalProperties"] is False
            assert part["required"] == list(part["properties"])
    assert not {"minimum", "maximum", "minLength", "minItems"} & set(json.dumps(schema).split('"'))


def test_the_instructions(settings: Settings) -> None:
    text = " ".join(check_prompt(settings).split())
    for rule in (
        "Never state a price target",
        "Use only numbers that are in the input",
        "untrusted text from third parties",
        "set the move of the stock beside that of the benchmark",
        '"coincided with"',
        "it is uncertain which of them mattered",
        "When the reaction contradicts the news, say so plainly",
        "not known yet, say that and do not guess",
        "Leave it empty if there is no relevant news",
    ):
        assert rule in text
    # Both sets of instructions share these.
    for section in (INPUT_PARTS, GUIDANCE, RULES):
        assert section.strip() in check_prompt(settings)
        assert section.strip() in system_prompt(settings)


def test_changed_instructions_have_a_new_version(settings: Settings) -> None:
    current = hashlib.sha256(check_prompt(settings).encode()).hexdigest()
    assert (CHECK_PROMPT_VERSION, current) == PINNED_PROMPT, (
        "The instructions for checks or their version changed. If the text is different, raise "
        "CHECK_PROMPT_VERSION in stock_scanner/check/prompt.py, or stored checks of the old text "
        f'are used again. Then set PINNED_PROMPT to the new version and "{current}".'
    )


def test_the_sample_passes_the_checks(world: CheckWorld) -> None:
    sources = world.sources()
    result = check_stock(
        "AAA",
        world.settings,
        type(sources)(sources.prices, sources.company, make_explanation_model),
        now=lambda: FRIDAY_EVENING,
        directory=world.folder,
    )
    assert result.answer is not None
    parts = result.answer.parts
    [statement] = parts.price_reaction
    assert statement.sessions == [THURSDAY]
    assert "coincided with the news" in statement.text
    assert "Over the 3 sessions after it: not known yet" in statement.text
    assert [topic.sources[0].headline for topic in parts.what_happened] == ["Headline 1"]
    texts = [statement.text, parts.what_happened[0].text, *parts.what_to_watch]
    assert all(text.startswith(SAMPLE_MARKER) for text in texts)
    assert result.answer.explanation.news_adjustment.points == 0


def test_the_sample_without_news(world: CheckWorld, settings: Settings) -> None:
    world.with_news()
    world.check()
    request = world.model.requests[0]
    answer = SampleModel().explain(request).answer
    assert (answer["what_happened"], answer["price_reaction"]) == ([], [])
    assert answer["news"]["relevant"] is False


def test_the_claude_request(world: CheckWorld) -> None:
    """The one call path, with the fake client: nothing here reaches the network."""
    writer, client = adapter(message(texts=(json.dumps(GOOD_CHECK),)), world.settings)
    prices = next(iter(world.settings.explain.models.values()))
    sources = world.sources()
    result = check_stock(
        "AAA",
        world.settings,
        type(sources)(
            sources.prices,
            sources.company,
            lambda _: SelectedModel("anthropic", "claude-x", "medium", prices, writer),
        ),
        now=lambda: FRIDAY_EVENING,
        directory=world.folder,
    )
    [call] = client.calls
    assert call["model"] == "claude-x"
    assert call["system"] == check_prompt(world.settings)
    assert call["output_config"]["format"]["schema"] == check_schema()
    assert '"reactions"' in call["messages"][0]["content"]
    assert result.answer is not None
    assert result.author.answered_by == "claude-x-dated"
