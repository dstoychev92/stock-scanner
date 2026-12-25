"""Buy ratings: from active signals to group scores, timing ratings and the buy rating.

All ratings are on an absolute scale from 0 to 100 and are computed for the whole
history. A stock has no rating (NaN) on a day on which it fails the universe filters.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd

from stock_scanner.config import GroupWeights, RatingColorSettings, RatingSettings
from stock_scanner.numeric import weighted_average, weighted_parts
from stock_scanner.signals.definitions import SIGNALS, SignalGroup

MAX_RATING = 100.0


class TimingVariant(StrEnum):
    """The two ways to combine the signal groups."""

    ALL_GROUPS = "all_groups"
    BEST_ENTRY = "best_entry"


@dataclass(frozen=True)
class VariantDescription:
    """How a timing rating is called and explained to the user."""

    name: str
    description: str


VARIANTS: dict[TimingVariant, VariantDescription] = {
    TimingVariant.ALL_GROUPS: VariantDescription(
        "All groups",
        "The weighted average of all six signal groups: trend, breakout, pullback, momentum, "
        "volume and relative strength.",
    ),
    TimingVariant.BEST_ENTRY: VariantDescription(
        "Best entry",
        "Breakout, pullback and momentum are alternative ways to enter, so only the best of "
        "the three counts, averaged with trend, volume and relative strength.",
    ),
}

# The buy rating that is shown first where only the two variants are compared.
DEFAULT_VARIANT = TimingVariant.ALL_GROUPS


class ListOrder(StrEnum):
    """The ratings that a list of stocks can be ranked by. Two of them are the `TimingVariant`s."""

    CHANCE = "chance"
    BEST_ENTRY = "best_entry"
    ALL_GROUPS = "all_groups"


CHANCE_NAME = "Chance of gain"
CHANCE_TEXT = (
    "How likely the price is higher at the end of the time span, in percent: how often it was so "
    "for past days on which stocks had similar indicator values. It is a statistic of the past "
    "and no promise."
)

# What the columns of a list are called. "Best entry" stays the name of the variant itself.
LIST_RATINGS: dict[ListOrder, VariantDescription] = {
    ListOrder.CHANCE: VariantDescription(CHANCE_NAME, CHANCE_TEXT),
    ListOrder.BEST_ENTRY: VariantDescription(
        "Good signs",
        "The buy rating by Best entry: how many of the classic good signs a stock shows today. It "
        "is no probability. " + VARIANTS[TimingVariant.BEST_ENTRY].description,
    ),
    ListOrder.ALL_GROUPS: VARIANTS[TimingVariant.ALL_GROUPS],
}

# The rating that a list of stocks is sorted by unless the user chooses another one.
DEFAULT_ORDER = ListOrder.CHANCE

# The groups that are alternative ways to enter, and the name of the best of them.
ENTRY_GROUPS = (SignalGroup.BREAKOUT, SignalGroup.PULLBACK, SignalGroup.MOMENTUM)
ENTRY = "entry"
ENTRY_NAME = "Entry"

# The two parts of a buy rating.
TIMING = "timing"
QUALITY = "quality"


@dataclass(frozen=True)
class BuyRating:
    """Buy ratings, dates x tickers.

    Attributes:
        rating: 0 to 100, NaN where there is no timing rating.
        timing_only: Whether the rating is the timing rating alone, for want of a
            quality rating. False where there is no rating.
        timing_points: What the timing rating adds to `rating`; all of it if timing-only.
        quality_points: What the quality rating adds; NaN if timing-only.
    """

    rating: pd.DataFrame
    timing_only: pd.DataFrame
    timing_points: pd.DataFrame
    quality_points: pd.DataFrame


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


def entry_score(groups: Mapping[SignalGroup, pd.DataFrame]) -> pd.DataFrame:
    """Return the highest score of the groups that are alternative ways to enter."""
    first, *others = (groups[group] for group in ENTRY_GROUPS)
    highest = first
    for other in others:
        highest = np.maximum(highest, other)
    return highest


def best_entry_group(groups: Mapping[SignalGroup, pd.DataFrame]) -> pd.DataFrame:
    """Return which entry group has the highest score; of equal ones the first counts.

    The order is that of `ENTRY_GROUPS`. When no entry signal is active, that is the
    first group, with a score of 0.
    """
    highest = entry_score(groups)
    best = pd.DataFrame(str(ENTRY_GROUPS[0]), index=highest.index, columns=highest.columns)
    for group in reversed(ENTRY_GROUPS):
        best = best.mask(groups[group] == highest, str(group))
    return best


def timing_ratings(
    groups: Mapping[SignalGroup, pd.DataFrame], eligible: pd.DataFrame, weights: GroupWeights
) -> dict[TimingVariant, pd.DataFrame]:
    """Return both timing ratings, dates x tickers; NaN where a stock is not eligible.

    Args:
        groups: The result of `group_scores`.
        eligible: Boolean, dates x tickers: passes the universe filters.
        weights: Weights of the groups and of the combined entry value.
    """
    by_name = weights.model_dump()
    return {
        variant: timing_rating(parts, eligible, by_name)
        for variant, parts in rating_parts(groups).items()
    }


def timing_rating(
    parts: Mapping[str, pd.DataFrame], eligible: pd.DataFrame, weights: Mapping[str, float]
) -> pd.DataFrame:
    """Return one timing rating, dates x tickers; NaN where a stock is not eligible.

    Args:
        parts: The scores of one variant, as `rating_parts` returns them.
        eligible: Boolean, dates x tickers: passes the universe filters.
        weights: A weight for at least every part. Only their ratio matters.
    """
    return weighted_average(parts, weights).where(eligible)


def timing_contributions(
    groups: Mapping[SignalGroup, pd.DataFrame], weights: GroupWeights
) -> dict[TimingVariant, dict[str, pd.DataFrame]]:
    """Return the points that each part adds to each timing rating.

    The parts of a variant add up to its rating in `timing_ratings`.

    Args:
        groups: The result of `group_scores`, or some of its dates.
        weights: Weights of the groups and of the combined entry value.

    Returns:
        Per variant, frames of points by the name of the part: the six groups for "all
        groups"; trend, `entry`, volume and relative strength for "best entry".
    """
    by_name = weights.model_dump()
    return {
        variant: weighted_parts(scores, by_name) for variant, scores in rating_parts(groups).items()
    }


def rating_parts(
    groups: Mapping[SignalGroup, pd.DataFrame],
) -> dict[TimingVariant, dict[str, pd.DataFrame]]:
    """Return the scores that each variant is the weighted average of, by name.

    The names are those of the fields of `GroupWeights`.
    """
    return {
        TimingVariant.ALL_GROUPS: {str(group): groups[group] for group in SignalGroup},
        TimingVariant.BEST_ENTRY: {
            str(SignalGroup.TREND): groups[SignalGroup.TREND],
            ENTRY: entry_score(groups),
            str(SignalGroup.VOLUME): groups[SignalGroup.VOLUME],
            str(SignalGroup.RELATIVE_STRENGTH): groups[SignalGroup.RELATIVE_STRENGTH],
        },
    }


def buy_rating(
    timing: pd.DataFrame, settings: RatingSettings, quality: pd.DataFrame | None = None
) -> BuyRating:
    """Combine a timing rating with the quality rating, where there is one.

    Args:
        timing: One timing rating, dates x tickers.
        settings: The weights of both parts.
        quality: Quality ratings, dates x tickers. Where it is missing or NaN, the buy
            rating is the timing rating alone.
    """
    if quality is None:
        quality = pd.DataFrame(np.nan, index=timing.index, columns=timing.columns)
    quality = quality.reindex_like(timing)
    parts = {TIMING: timing, QUALITY: quality}
    weights = buy_weights(settings)
    points = weighted_parts(parts, weights)
    return BuyRating(
        rating=weighted_average(parts, weights).where(quality.notna(), timing),
        timing_only=quality.isna() & timing.notna(),
        timing_points=points[TIMING].where(quality.notna(), timing),
        quality_points=points[QUALITY].where(timing.notna()),
    )


@dataclass(frozen=True)
class AdjustedRating:
    """A buy rating with the news adjustment. The three values always stay together.

    Attributes:
        base: The buy rating that the code computed.
        adjustment: The points that the news adds or takes away.
        final: Their sum, limited to 0 to 100.
    """

    base: float
    adjustment: int
    final: float


def adjusted_rating(base: float, points: int, lowest: int, highest: int) -> AdjustedRating:
    """Apply a news adjustment to a buy rating.

    Args:
        base: The buy rating; for a stock without a quality rating that is its timing rating.
        points: The adjustment.
        lowest: The lowest adjustment that is allowed (`[explain] adjustment_min`).
        highest: The highest one (`[explain] adjustment_max`).

    Raises:
        ValueError: If the adjustment is outside its limits.
    """
    if not lowest <= points <= highest:
        raise ValueError(f"an adjustment of {points} is not between {lowest} and {highest}")
    return AdjustedRating(base, points, min(max(base + points, 0.0), MAX_RATING))


def buy_weights(settings: RatingSettings) -> dict[str, float]:
    """Return the shares of the timing and the quality rating in the buy rating; their sum is 1."""
    total = settings.timing_weight + settings.quality_weight
    return {TIMING: settings.timing_weight / total, QUALITY: settings.quality_weight / total}


def rating_color(rating: float | None, settings: RatingColorSettings) -> str | None:
    """Return the CSS colour of a rating, red at 0 to green at 100; None without a rating.

    Ratings outside 0 to 100 get the colour of the nearest end.
    """
    if rating is None or math.isnan(rating):
        return None
    hue = min(max(rating, 0.0), MAX_RATING) * settings.hue_per_point
    return f"hsl({hue:.0f}, {settings.saturation_percent}%, {settings.lightness_percent}%)"
