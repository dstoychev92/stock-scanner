"""The three strategies, the parts of their ratings and the orders of a list of stocks.

These are names and descriptions only. Which signals count, and how much, are settings
(`[strategies]`), and `stock_scanner/rating.py` computes the ratings.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class Strategy(StrEnum):
    """The kinds of trades that a stock is rated for, the shortest first."""

    SHORT_TERM = "short_term"
    MEDIUM_TERM = "medium_term"
    LONG_TERM = "long_term"


@dataclass(frozen=True)
class ComponentDescription:
    """How one part of a strategy rating is called and explained to the user."""

    name: str
    description: str


@dataclass(frozen=True)
class StrategyDescription:
    """How a strategy is called and explained to the user.

    `components` are the parts of its rating by their id in the settings.
    """

    name: str
    holding_time: str
    description: str
    components: Mapping[str, ComponentDescription]


STRATEGIES: dict[Strategy, StrategyDescription] = {
    Strategy.SHORT_TERM: StrategyDescription(
        "Short-term",
        "days to about two weeks",
        "Buys a fresh turn upwards and sells soon. The rating looks for a signal of the last "
        "days that is backed by an uptrend and by buying volume. Company quality does not count.",
        {
            "entry_trigger": ComponentDescription(
                "Entry trigger", "A sign of the last days that the price is turning up."
            ),
            "uptrend": ComponentDescription(
                "Uptrend behind it", "The price was already rising before the trigger."
            ),
            "volume": ComponentDescription(
                "Buying volume", "More shares change hands on up days than on down days."
            ),
        },
    ),
    Strategy.MEDIUM_TERM: StrategyDescription(
        "Medium-term",
        "weeks to about three months",
        "Rides an established uptrend from a good entry. The rating looks for the trend, a "
        "breakout, pullback or trend change to enter on, strength against other stocks and "
        "volume. Company quality counts a little.",
        {
            "uptrend": ComponentDescription(
                "Uptrend", "The price rises above its averages, with higher lows and highs."
            ),
            "entry": ComponentDescription(
                "Entry", "A breakout, a pullback in the trend or a change of trend to enter on."
            ),
            "relative_strength": ComponentDescription(
                "Relative strength", "The stock did better than most others."
            ),
            "volume": ComponentDescription("Volume", "The volume confirms the rise."),
        },
    ),
    Strategy.LONG_TERM: StrategyDescription(
        "Long-term",
        "months to a year and more",
        "Holds a good company while its long trend lasts. Half of the rating is company "
        "quality; the rest looks for a long uptrend, strength against other stocks and steady "
        "buying.",
        {
            "long_trend": ComponentDescription(
                "Long trend", "The price rises on the weekly chart and above its long averages."
            ),
            "relative_strength": ComponentDescription(
                "Relative strength", "The stock did better than most others."
            ),
            "accumulation": ComponentDescription(
                "Accumulation", "The volume shows steady buying over months."
            ),
        },
    ),
}

STRATEGY_RATING_TEXT = (
    "A strategy rating is a checklist: how many of the good signs for this kind of trade a stock "
    "shows today, from 0 to 100. It is not the chance that the price rises."
)
BEST_STRATEGY_NAME = "Strategy"


def best_strategy_text(min_rating: float) -> str:
    """Return how the strategy that fits a stock best is chosen."""
    return (
        "The strategy with the highest rating; of equal ones the shorter. None if even the "
        f"highest rating is below {min_rating:g}."
    )


class ListOrder(StrEnum):
    """What a list of rated stocks can be ordered by, the highest rating first."""

    BEST = "best"
    SHORT_TERM = "short_term"
    MEDIUM_TERM = "medium_term"
    LONG_TERM = "long_term"

    @property
    def strategy(self) -> Strategy | None:
        """The strategy whose rating counts; None if that of the best one does."""
        return None if self is ListOrder.BEST else Strategy(self)


DEFAULT_ORDER = ListOrder.BEST


@dataclass(frozen=True)
class OrderDescription:
    """How an order is called and explained to the user."""

    name: str
    description: str


TIES_TEXT = (
    "Stocks with the same rating share a rank. Among them the one with the higher mean of its "
    "three strategy ratings comes first, because it fits several kinds of trade and not only one, "
    "then the ticker decides."
)
ORDERS: dict[ListOrder, OrderDescription] = {
    ListOrder.BEST: OrderDescription(
        "Best strategy",
        "By the rating of the strategy that fits each stock best. Stocks that no strategy fits "
        f"come last. {TIES_TEXT}",
    ),
    **{
        ListOrder(strategy): OrderDescription(
            entry.name, f"By the {entry.name} rating. {TIES_TEXT}"
        )
        for strategy, entry in STRATEGIES.items()
    },
}


@dataclass(frozen=True)
class RetiredRating:
    """A rating that is not computed any more, but that old records still have."""

    name: str
    retired_on: str


# Old entries of the history log, checks and explanations keep the ratings they were made with.
RETIRED_RATINGS: dict[str, RetiredRating] = {
    "all_groups": RetiredRating("All groups", "2026-12-25"),
    "best_entry": RetiredRating("Best entry", "2026-12-25"),
}


def rating_name(rating_id: str) -> str:
    """Return the name of a strategy rating, or of a retired rating with the day it ended.

    Raises:
        KeyError: If there never was such a rating.
    """
    retired = RETIRED_RATINGS.get(rating_id)
    if retired is not None:
        return f"{retired.name} (retired on {retired.retired_on})"
    if rating_id not in list(Strategy):
        raise KeyError(rating_id)
    return STRATEGIES[Strategy(rating_id)].name
