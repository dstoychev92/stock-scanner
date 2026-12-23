"""Checks the answer of a model against its input and turns it into an explanation.

An answer that breaks a rule is refused with the reason. It is never repaired.
"""

from collections.abc import Mapping
from typing import Any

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
)
from stock_scanner.rating import adjusted_rating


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
    try:
        parsed = Answer.model_validate(answer)
    except ValidationError as error:
        first = error.errors()[0]
        place = ".".join(str(part) for part in first["loc"])
        raise InvalidAnswerError(f"the answer has a wrong form: {place}, {first['msg']}") from None
    _check_texts(parsed)
    _check_outlook(parsed, settings)
    _check_news(parsed, stock)
    _check_adjustment(parsed, stock, settings)

    sources = {item_id: _source(item_id, stock) for item_id in stock.news}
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
                SourcedClaim(text=claim.text, sources=[sources[item] for item in claim.news_ids])
                for claim in parsed.news.claims
            ],
        ),
        news_adjustment=NewsAdjustment(
            points=adjustment.points,
            reason=adjustment.reason,
            source=None if adjustment.news_id is None else sources[adjustment.news_id],
        ),
        ratings={
            str(variant): adjusted_rating(
                base, adjustment.points, explain.adjustment_min, explain.adjustment_max
            )
            for variant, base in stock.buy_ratings.items()
        },
    )


def _check(rule: bool, problem: str) -> None:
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
        _check(bool(text.strip()), f"{place} is empty")
    _check(
        MIN_RISKS <= len(answer.risks) <= MAX_RISKS,
        f"{len(answer.risks)} risks instead of {MIN_RISKS} to {MAX_RISKS}",
    )


def _check_outlook(answer: Answer, settings: Settings) -> None:
    outlook, horizons = answer.outlook, settings.backtest.horizons
    _check(
        outlook.horizon_sessions in horizons,
        f"a horizon of {outlook.horizon_sessions} sessions, which is not one of {horizons}",
    )
    _check(
        MIN_PROBABILITY <= outlook.probability_percent <= MAX_PROBABILITY,
        f"a probability of {outlook.probability_percent}%, which is not between "
        f"{MIN_PROBABILITY} and {MAX_PROBABILITY}",
    )


def _check_news(answer: Answer, stock: StockInput) -> None:
    for claim in answer.news.claims:
        _check(bool(claim.news_ids), "a claim about the news without a news item")
        for item_id in claim.news_ids:
            _check(item_id in stock.news, f"the news item {item_id!r}, which is not in the input")


def _check_adjustment(answer: Answer, stock: StockInput, settings: Settings) -> None:
    adjustment = answer.news_adjustment
    points, item_id = adjustment.points, adjustment.news_id
    lowest, highest = settings.explain.adjustment_min, settings.explain.adjustment_max
    _check(
        lowest <= points <= highest,
        f"a news adjustment of {points} points, which is not between {lowest} and {highest}",
    )
    if points == 0:
        _check(item_id is None, "a news item for a news adjustment of 0 points")
        return
    _check(item_id is not None, f"a news adjustment of {points} points without a news item")
    _check(item_id in stock.news, f"the news item {item_id!r}, which is not in the input")
    _check(answer.news.relevant, f"a news adjustment of {points} points without relevant news")


def _source(item_id: str, stock: StockInput) -> NewsSource:
    item = stock.news[item_id]
    return NewsSource(
        id=item_id,
        headline=item.headline,
        source=item.source,
        date=item.published_at.date(),
        link=item.link,
    )
