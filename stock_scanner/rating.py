"""Ratings: from active signals to group scores, strategy ratings and the best strategy.

All ratings are on an absolute scale from 0 to 100. The signs part of a strategy rating is computed
for the whole history. A stock has none (NaN) on a day on which it fails the universe filters.
Company quality is known for today only, so it joins one stock at a time (`strategy_rating`).
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeVar

import pandas as pd

from stock_scanner.config import (
    ComponentMode,
    RatingColorSettings,
    StrategiesSettings,
    StrategySettings,
)
from stock_scanner.numeric import weighted_average, weighted_parts
from stock_scanner.signals.definitions import SIGNALS, SignalGroup
from stock_scanner.strategies import Strategy

Rating = TypeVar("Rating", float, pd.DataFrame)

MAX_RATING = 100.0

# Ratings that differ by less than this are equal; only rounding errors are that small.
_EQUAL_DECIMALS = 6

# The two parts of a strategy rating.
_SIGNS = "signs"
_QUALITY = "quality"


def group_scores(active: Mapping[str, pd.DataFrame]) -> dict[SignalGroup, pd.DataFrame]:
    """Return per signal group the share of its signals that are active, 0 to 100.

    Args:
        active: Boolean frames, dates x tickers, by signal id (`UniverseSignals.active`).
    """
    scores = {}
    for group in SignalGroup:
        members = [active[signal.id] for signal in SIGNALS.values() if signal.group == group]
        count = sum(member.astype(float) for member in members)
        scores[group] = MAX_RATING * count / len(members)
    return scores


def component_scores(
    active: Mapping[str, pd.DataFrame], settings: StrategySettings
) -> dict[str, pd.DataFrame]:
    """Return the score of every component of a strategy, 0 to 100, by its id.

    Args:
        active: Boolean frames by signal id (`UniverseSignals.active`), or some of their dates.
        settings: The components of the strategy.
    """
    scores = {}
    for name, component in settings.components.items():
        members = [active[signal].astype(float) for signal in component.signals]
        count = sum(members)
        share = count / len(members)
        scores[name] = MAX_RATING * (
            share if component.mode is ComponentMode.SHARE else (count > 0).astype(float)
        )
    return scores


def signs_ratings(
    active: Mapping[str, pd.DataFrame], eligible: pd.DataFrame, settings: StrategiesSettings
) -> dict[Strategy, pd.DataFrame]:
    """Return the signs part of every strategy rating, dates x tickers.

    It is the weighted average of the components; NaN where a stock is not eligible.

    Args:
        active: Boolean frames, dates x tickers, by signal id (`UniverseSignals.active`).
        eligible: Boolean, dates x tickers: passes the universe filters.
        settings: The components and weights of the strategies.
    """
    ratings = {}
    for strategy in Strategy:
        own = settings.of(strategy)
        scores = component_scores(active, own)
        ratings[strategy] = weighted_average(scores, own.weights).where(eligible)
    return ratings


@dataclass(frozen=True)
class StrategyRating:
    """The rating of one stock for one strategy, and what it is made of.

    Attributes:
        rating: 0 to 100.
        signs: The signs part, 0 to 100, as if there were no company quality.
        signs_only: Whether company quality should be part of the rating, but the stock has no
            quality rating, so that the rating is the signs part alone.
        contributions: The points that each component adds to `rating`, by its id.
        quality_points: The points that company quality adds. They and the contributions add up to
            `rating`.
    """

    rating: float
    signs: float
    signs_only: bool
    contributions: dict[str, float]
    quality_points: float


def strategy_rating(
    scores: Mapping[str, float], settings: StrategySettings, quality: float | None
) -> StrategyRating:
    """Combine the components of one stock with its quality rating.

    Args:
        scores: The score of every component, 0 to 100.
        settings: The weights of the components and of the quality rating.
        quality: The quality rating of the company, 0 to 100; None if it has none.
    """
    share = quality_share(settings, quality)
    signs = weighted_average(scores, settings.weights)
    parts = {_SIGNS: signs, _QUALITY: quality or 0.0}
    weights = {_SIGNS: 1 - share, _QUALITY: share}
    return StrategyRating(
        rating=weighted_average(parts, weights),
        signs=signs,
        signs_only=quality is None and settings.quality_weight > 0,
        contributions={
            name: (1 - share) * points
            for name, points in weighted_parts(scores, settings.weights).items()
        },
        quality_points=weighted_parts(parts, weights)[_QUALITY],
    )


def quality_share(settings: StrategySettings, quality: float | None) -> float:
    """Return the share of company quality in the rating of a stock; 0 without a quality rating."""
    return 0.0 if quality is None else settings.quality_weight


def best_strategy(ratings: Mapping[str, float], min_rating: float) -> Strategy | None:
    """Return the strategy that fits a stock best; None if none reaches the lowest rating.

    It is the one with the highest rating, and of equal ones the shorter.

    Args:
        ratings: The rating of the stock by strategy. NaN, or a missing strategy, never wins.
        min_rating: The rating from which on a strategy fits (`[strategies] min_rating`).
    """
    known = {
        strategy: comparable(ratings[strategy])
        for strategy in Strategy
        if not math.isnan(ratings.get(strategy, math.nan))
    }
    # `max` returns the first of equal ones, and the shortest strategy comes first.
    best = max(known, key=known.__getitem__, default=None)
    return best if best is not None and fits(known[best], min_rating) else None


def comparable(rating: Rating) -> Rating:
    """Return ratings without rounding errors, so that equal ratings compare as equal."""
    return round(rating, _EQUAL_DECIMALS)


def fits(rating: Rating, min_rating: float) -> bool | pd.DataFrame:
    """Return whether a strategy with this rating fits a stock; never without a rating (NaN).

    Args:
        rating: One rating, or a frame of them.
        min_rating: The rating from which on a strategy fits (`[strategies] min_rating`).
    """
    return comparable(rating) >= min_rating


@dataclass(frozen=True)
class AdjustedRating:
    """A rating with the news adjustment. The three values always stay together.

    Attributes:
        base: The rating that the code computed.
        adjustment: The points that the news adds or takes away.
        final: Their sum, limited to 0 to 100.
    """

    base: float
    adjustment: int
    final: float


def adjusted_rating(base: float, points: int, lowest: int, highest: int) -> AdjustedRating:
    """Apply a news adjustment to a rating.

    Args:
        base: The rating that the code computed.
        points: The adjustment.
        lowest: The lowest adjustment that is allowed (`[explain] adjustment_min`).
        highest: The highest one (`[explain] adjustment_max`).

    Raises:
        ValueError: If the adjustment is outside its limits.
    """
    if not lowest <= points <= highest:
        raise ValueError(f"an adjustment of {points} is not between {lowest} and {highest}")
    return AdjustedRating(base, points, min(max(base + points, 0.0), MAX_RATING))


def rating_color(rating: float | None, settings: RatingColorSettings) -> str | None:
    """Return the CSS colour of a rating, red at 0 to green at 100; None without a rating.

    Ratings outside 0 to 100 get the colour of the nearest end.
    """
    if rating is None or math.isnan(rating):
        return None
    hue = min(max(rating, 0.0), MAX_RATING) * settings.hue_per_point
    return f"hsl({hue:.0f}, {settings.saturation_percent}%, {settings.lightness_percent}%)"
