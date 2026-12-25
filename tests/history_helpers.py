"""Builders for the tests of the history log and the track record."""

from dataclasses import replace
from datetime import UTC, date, datetime

from stock_scanner.explain.base_rate import BaseRate
from stock_scanner.explain.explanation import (
    Explanation,
    Invalidation,
    News,
    NewsAdjustment,
    Outlook,
)
from stock_scanner.explain.schema import Direction
from stock_scanner.history.entry import (
    Headline,
    LogEntry,
    LoggedExplanation,
    LoggedLevel,
    LoggedRating,
    LogSource,
    Track,
)
from stock_scanner.history.outcomes import Outcome, OutcomeState, UnavailableReason
from stock_scanner.invalidation import InvalidationSource
from stock_scanner.rating import AdjustedRating

LOGGED = datetime(2024, 6, 14, 22, 0, tzinfo=UTC)
DAY = date(2024, 6, 14)


def rate(horizon: int, above: float) -> BaseRate:
    return BaseRate(horizon, above, 412, "Trend + Momentum", False)


def written(
    probability: int = 65,
    direction: str = "above",
    horizon: int = 20,
    *,
    provider: str = "anthropic",
    model: str = "m",
    points: int = 0,
    rates: tuple[BaseRate, ...] | None = None,
    record_id: int = 1,
) -> LoggedExplanation:
    """An explanation with this outlook; by default every horizon has a base rate of 55."""
    rates = tuple(rate(sessions, 55.0) for sessions in (5, 20, 60)) if rates is None else rates
    return LoggedExplanation(
        record_id=record_id,
        provider=provider,
        model=model,
        answered_by=f"{model}-dated",
        effort="medium",
        prompt_version="2",
        content=Explanation(
            why_now="Why.",
            company_quality="Quality.",
            what_to_expect="Expect.",
            outlook=Outlook(
                direction=Direction(direction),
                probability_percent=probability,
                horizon_sessions=horizon,
                difference_from_base_rate="None.",
                base_rate=next((entry for entry in rates if entry.horizon == horizon), None),
            ),
            risks=["Risk."],
            invalidation=Invalidation(text="Below.", price=95.0, name="Low"),
            news=News(relevant=False, summary="Nothing.", claims=[]),
            news_adjustment=NewsAdjustment(points=points, reason="A reason.", source=None),
            ratings={
                "short_term": AdjustedRating(50.0, points, 50.0 + points),
                "medium_term": AdjustedRating(60.0, points, 60.0 + points),
                "long_term": AdjustedRating(70.0, points, 70.0 + points),
            },
        ),
        base_rates=rates,
    )


def log_entry(
    ticker: str = "AAA",
    day: date = DAY,
    explanation: LoggedExplanation | None = None,
    base: float = 50.0,
    **values: object,
) -> LogEntry:
    """A rated top stock, logged on the evening of the scan date.

    Its news adjustment is that of the explanation.
    """
    points = None if explanation is None else explanation.content.news_adjustment.points
    entry = LogEntry(
        logged_at=datetime.combine(day, LOGGED.timetz()),
        scan_date=day,
        ticker=ticker,
        source=LogSource.DAILY_RUN,
        track=Track.MAIN,
        run_id=None,
        top_group=True,
        name=f"{ticker} Inc.",
        sector="Tech",
        close=100.0,
        ratings={
            "short_term": LoggedRating(40.0, base, base + (points or 0), False),
            "medium_term": LoggedRating(45.0, base + 10, base + 10 + (points or 0), False),
            "long_term": LoggedRating(50.0, base + 20, base + 20 + (points or 0), False),
        },
        best_strategy="long_term",
        quality=62.5,
        adjustment=points,
        group_scores={"trend": 100.0},
        signals=("T1", "V1"),
        exclusion_reasons=(),
        invalidation=LoggedLevel(95.0, InvalidationSource.LOW_SINCE_SWING_LOW),
        market_score=56.0,
        headlines=(Headline("N1", LOGGED, "News", "Wire", None),),
        explanation=explanation,
    )
    return replace(entry, **values)


def outcome(
    ticker: str = "AAA",
    day: date = DAY,
    horizon: int = 20,
    change: float | None = 1.0,
    target: date = date(2024, 7, 15),
) -> Outcome:
    """A known outcome, or one that never will be known if `change` is None."""
    known = change is not None
    return Outcome(
        ticker=ticker,
        scan_date=day,
        horizon=horizon,
        target_date=target,
        state=OutcomeState.KNOWN if known else OutcomeState.UNAVAILABLE,
        start_close=100.0 if known else None,
        end_close=100.0 + change if known else None,
        return_percent=change,
        reason=None if known else UnavailableReason.PRICES_ENDED,
        filled_at=LOGGED,
    )
