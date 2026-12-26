"""Checks the answer of a model against its input and turns it into an explanation.

An answer that breaks a rule is refused with the reason. It is never repaired.
"""

from collections.abc import Iterable, Mapping
from typing import Any, TypeVar

from pydantic import ValidationError

from stock_scanner.config import Settings
from stock_scanner.explain.explanation import (
    Explanation,
    Invalidation,
    News,
    NewsAdjustment,
    NewsSource,
    Outlook,
    SourcedClaim,
)
from stock_scanner.explain.inputs import StockInput
from stock_scanner.explain.provider import InvalidAnswerError
from stock_scanner.explain.schema import (
    MAX_PROBABILITY,
    MAX_RISKS,
    MIN_PROBABILITY,
    MIN_RISKS,
    Answer,
    NewsKind,
)
from stock_scanner.rating import adjusted_rating

Form = TypeVar("Form", bound=Answer)


def checked_explanation(
    answer: Mapping[str, Any], stock: StockInput, settings: Settings
) -> Explanation:
    """Return the explanation that an answer holds.

    Args:
        answer: The JSON object that the model returned.
        stock: The input that it answers.
        settings: The horizons, and the limits of the news adjustment.

    Raises:
        InvalidAnswerError: If the answer breaks a rule.
    """
    return to_explanation(parsed_answer(answer, Answer), stock, settings)


def parsed_answer(answer: Mapping[str, Any], form: type[Form]) -> Form:
    """Return an answer as an object of its form.

    Raises:
        InvalidAnswerError: If it has another form.
    """
    try:
        return form.model_validate(answer)
    except ValidationError as error:
        first = error.errors()[0]
        place = ".".join(str(part) for part in first["loc"])
        raise InvalidAnswerError(f"the answer has a wrong form: {place}, {first['msg']}") from None


def to_explanation(parsed: Answer, stock: StockInput, settings: Settings) -> Explanation:
    """Check the parts of an answer that make up an explanation, and return that.

    Raises:
        InvalidAnswerError: If one of them breaks a rule.
    """
    _check_texts(parsed)
    _check_outlook(parsed, settings)
    _check_news(parsed, stock)
    _check_adjustment(parsed, stock, settings)

    adjustment, level = parsed.news_adjustment, stock.invalidation
    explain = settings.explain
    return Explanation(
        why_now=parsed.why_now,
        company_quality=parsed.company_quality,
        what_to_expect=parsed.what_to_expect,
        outlook=Outlook(
            **parsed.outlook.model_dump(),
            base_rate=stock.base_rates.get(parsed.outlook.horizon_sessions),
        ),
        risks=parsed.risks,
        invalidation=Invalidation(
            text=parsed.invalidation,
            price=None if level is None else level.price,
            name=None if level is None else level.name,
        ),
        news=News(
            relevant=parsed.news.relevant,
            summary=parsed.news.summary,
            claims=[
                SourcedClaim(text=claim.text, sources=news_sources(claim.news_ids, stock))
                for claim in parsed.news.claims
            ],
        ),
        news_adjustment=NewsAdjustment(
            points=adjustment.points,
            reason=adjustment.reason,
            source=None if adjustment.news_id is None else _source(adjustment.news_id, stock),
            news_kind=adjustment.news_kind,
        ),
        ratings={
            str(strategy): adjusted_rating(
                base, adjustment.points, explain.adjustment_min, explain.adjustment_max
            )
            for strategy, base in stock.ratings.items()
        },
    )


def news_sources(news_ids: Iterable[str], stock: StockInput) -> list[NewsSource]:
    """Return the news items that an answer cites, instead of their ids.

    Raises:
        InvalidAnswerError: If one of them is not in the input.
    """
    check_news_ids(news_ids, stock)
    return [_source(item_id, stock) for item_id in news_ids]


def check_news_ids(news_ids: Iterable[str], stock: StockInput) -> None:
    """Refuse an answer that cites a news item which is not in the input."""
    for item_id in news_ids:
        check_rule(item_id in stock.news, f"the news item {item_id!r}, which is not in the input")


def check_text(place: str, text: str) -> None:
    """Refuse an answer with an empty text."""
    check_rule(bool(text.strip()), f"{place} is empty")


def check_rule(rule: bool, problem: str) -> None:
    """Refuse an answer that breaks a rule.

    Raises:
        InvalidAnswerError: If `rule` is false.
    """
    if not rule:
        raise InvalidAnswerError(problem)


def _check_texts(answer: Answer) -> None:
    texts = {
        "why_now": answer.why_now,
        "company_quality": answer.company_quality,
        "what_to_expect": answer.what_to_expect,
        "outlook.difference_from_base_rate": answer.outlook.difference_from_base_rate,
        "invalidation": answer.invalidation,
        "news.summary": answer.news.summary,
        "news_adjustment.reason": answer.news_adjustment.reason,
        **{f"risks.{number}": risk for number, risk in enumerate(answer.risks)},
        **{f"news.claims.{number}": c.text for number, c in enumerate(answer.news.claims)},
    }
    for place, text in texts.items():
        check_text(place, text)
    check_rule(
        MIN_RISKS <= len(answer.risks) <= MAX_RISKS,
        f"{len(answer.risks)} risks instead of {MIN_RISKS} to {MAX_RISKS}",
    )


def _check_outlook(answer: Answer, settings: Settings) -> None:
    outlook, horizons = answer.outlook, settings.backtest.horizons
    check_rule(
        outlook.horizon_sessions in horizons,
        f"a horizon of {outlook.horizon_sessions} sessions, which is not one of {horizons}",
    )
    check_rule(
        MIN_PROBABILITY <= outlook.probability_percent <= MAX_PROBABILITY,
        f"a probability of {outlook.probability_percent}%, which is not between "
        f"{MIN_PROBABILITY} and {MAX_PROBABILITY}",
    )


def _check_news(answer: Answer, stock: StockInput) -> None:
    for claim in answer.news.claims:
        check_rule(bool(claim.news_ids), "a claim about the news without a news item")
        check_news_ids(claim.news_ids, stock)


def _check_adjustment(answer: Answer, stock: StockInput, settings: Settings) -> None:
    adjustment = answer.news_adjustment
    points, item_id = adjustment.points, adjustment.news_id
    lowest, highest = settings.explain.adjustment_min, settings.explain.adjustment_max
    check_rule(
        lowest <= points <= highest,
        f"a news adjustment of {points} points, which is not between {lowest} and {highest}",
    )
    kind = adjustment.news_kind
    if points == 0:
        check_rule(item_id is None, "a news item for a news adjustment of 0 points")
        check_rule(
            kind is NewsKind.NONE, f"the kind of news {kind.value!r} for an adjustment of 0 points"
        )
        return
    check_rule(
        kind is not NewsKind.NONE, f"a news adjustment of {points} points without a kind of news"
    )
    check_rule(item_id is not None, f"a news adjustment of {points} points without a news item")
    check_news_ids([item_id], stock)
    check_rule(answer.news.relevant, f"a news adjustment of {points} points without relevant news")


def _source(item_id: str, stock: StockInput) -> NewsSource:
    item = stock.news[item_id]
    return NewsSource(
        id=item_id,
        headline=item.headline,
        source=item.source,
        date=item.published_at.date(),
        link=item.link,
    )
