"""The stand-in for an AI model: explanations written by code, marked as samples.

It works from the input document alone, like a model does, and costs nothing.
"""

import json
from typing import Any, TypeVar

from stock_scanner.check.sample import REACTIONS, sample_check
from stock_scanner.explain.explanation import Record
from stock_scanner.explain.provider import NO_USAGE, ExplanationRequest, ModelReply
from stock_scanner.explain.schema import (
    MAX_PROBABILITY,
    MIN_PROBABILITY,
    Answer,
    Direction,
    NewsAdjustmentAnswer,
    NewsAnswer,
    NewsKind,
    OutlookAnswer,
)
from stock_scanner.explain.texts import marked
from stock_scanner.numeric import rounded
from stock_scanner.texts import EARNINGS_FLAG, NO_LEVEL_TEXT

# Stored as the id of the model that answered.
SAMPLE_MODEL = "sample"

Text = TypeVar("Text", bound=Record)


class SampleModel:
    """Writes the same answer for the same document, always."""

    def explain(self, request: ExplanationRequest) -> ModelReply:
        """Answer a request without any model."""
        document = json.loads(request.document)
        answer = _explanation(document)
        if REACTIONS in document:
            answer = sample_check(answer, document)
        return ModelReply(answer.model_dump(mode="json"), NO_USAGE, SAMPLE_MODEL)


def _explanation(document: dict[str, Any]) -> Answer:
    rate = _default_rate(document)
    return Answer(
        why_now=marked(_why_now(document)),
        company_quality=marked(_company_quality(document)),
        what_to_expect=marked(_what_to_expect(rate)),
        outlook=_outlook(document, rate),
        risks=[marked(risk) for risk in _risks(document)],
        invalidation=marked(_invalidation(document)),
        news=NewsAnswer(relevant=False, summary=marked("The news was not read."), claims=[]),
        news_adjustment=NewsAdjustmentAnswer(
            points=0,
            reason=marked("The news was not read, so it changes nothing."),
            news_id=None,
            news_kind=NewsKind.NONE,
        ),
    )


def without_markers(sample: Text) -> Text:
    """Return a sample without the marker in each text, for a display that shows it once.

    What is stored keeps the markers.
    """
    text = sample.model_dump_json().replace(marked(""), "")
    return type(sample).model_validate_json(text)


def without_marker(text: str) -> str:
    """Return one text of a sample without its marker."""
    return text.removeprefix(marked(""))


def _default_rate(document: dict[str, Any]) -> dict[str, Any] | None:
    outlook = document["outlook"]
    horizon = outlook["default_horizon_sessions"]
    return next(
        (rate for rate in outlook["base_rates"] if rate["horizon_sessions"] == horizon), None
    )


def _why_now(document: dict[str, Any]) -> str:
    names = [signal["name"] for signal in document["active_signals"]]
    text = f"Active signals: {', '.join(names)}." if names else "No signal is active."
    since = document.get("held_since")
    return text if since is None else f"{text} You have held this stock since {since}."


def _company_quality(document: dict[str, Any]) -> str:
    quality = document["company_quality"]
    if quality is None or quality["rating"] is None:
        return document["ratings"]["no_quality_reason"] or "There is no quality rating."
    return (
        f"The quality rating is {quality['rating']} of 100, from {quality['figures_available']} "
        f"of {quality['figures_total']} figures."
    )


def _what_to_expect(rate: dict[str, Any] | None) -> str:
    if rate is None:
        return "The backtest has too few cases for a base rate."
    return (
        f"{rate['above_percent']}% of {rate['cases']:,} past cases ({rate['past_days']}) ended "
        f"with a gain after {rate['horizon_sessions']} sessions."
    )


def _outlook(document: dict[str, Any], rate: dict[str, Any] | None) -> OutlookAnswer:
    if rate is None:
        direction, percent = Direction.ABOVE, float(MIN_PROBABILITY)
        difference = "There is no base rate to start from."
    else:
        is_above = rate["above_percent"] >= MIN_PROBABILITY
        direction = Direction.ABOVE if is_above else Direction.BELOW
        percent = rate[f"{direction}_percent"]
        difference = (
            "The probability of a sample equals the base rate, as a whole number of at most "
            f"{MAX_PROBABILITY}%."
        )
    return OutlookAnswer(
        direction=direction,
        probability_percent=min(max(int(rounded(percent)), MIN_PROBABILITY), MAX_PROBABILITY),
        horizon_sessions=document["outlook"]["default_horizon_sessions"],
        difference_from_base_rate=marked(difference),
    )


def _risks(document: dict[str, Any]) -> list[str]:
    risks = ["Past cases say nothing certain about this one."]
    earnings = document["earnings"]
    if earnings is not None and earnings[EARNINGS_FLAG]:
        risks.append(f"The next earnings report is due on {earnings['next_report']}.")
    return risks


def _invalidation(document: dict[str, Any]) -> str:
    level = document["invalidation"]
    if level is None:
        return NO_LEVEL_TEXT
    return f"{level['meaning']} The level is taken from: {level['taken_from']}."
