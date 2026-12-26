"""The registry of triggers: what can raise an alert, how serious it is and what it suggests.

The rules themselves are in `rules.py`, and their sentences with the numbers of the settings in
`texts.py`. Names, levels and actions were fixed before the first run on real prices.
"""

from dataclasses import dataclass
from enum import StrEnum


class TriggerId(StrEnum):
    """What can raise an alert, in the order in which alerts of one level are shown."""

    INVALIDATION_BROKEN = "invalidation_broken"
    STOP_REACHED = "stop_reached"
    EXIT_LEVEL_BROKEN = "exit_level_broken"
    UPTREND_LOST = "uptrend_lost"
    LARGE_FALL = "large_fall"
    BELOW_AVERAGE_50 = "below_average_50"
    BELOW_AVERAGE_200 = "below_average_200"
    LONG_TREND_LOST = "long_trend_lost"
    RATING_FELL = "rating_fell"
    NEW_WARNING_SIGN = "new_warning_sign"
    NEWS_NEGATIVE = "news_negative"
    EARNINGS_SOON = "earnings_soon"
    WEAKER_THAN_INDEX = "weaker_than_index"
    MARKET_TURNED_DOWN = "market_turned_down"
    SELL_LEVEL_REACHED = "sell_level_reached"
    TIME_LIMIT_PASSED = "time_limit_passed"


class AlertKind(StrEnum):
    """Whether something got worse, or the plan of a purchase came to one of its points."""

    TROUBLE = "trouble"
    PLAN = "plan"


class AlertLevel(StrEnum):
    """How serious an alert is, the most serious first. Plan events are apart."""

    SERIOUS = "serious"
    WARNING = "warning"
    NOTICE = "notice"
    PLAN = "plan"


class Occurrence(StrEnum):
    """Whether a trigger holds for a time or happens on a day."""

    CONDITION = "condition"
    EVENT = "event"


class ActionKind(StrEnum):
    """What an alert can suggest, the mildest first."""

    KEEP_WATCHING = "keep_watching"
    TAKE_PRECAUTION = "take_precaution"
    CONSIDER_REDUCING = "consider_reducing"
    CONSIDER_SELLING = "consider_selling"


@dataclass(frozen=True)
class LevelDescription:
    """What the alerts of a level are called together, and what they have in common."""

    name: str
    description: str


LEVELS: dict[AlertLevel, LevelDescription] = {
    AlertLevel.SERIOUS: LevelDescription(
        "Serious", "The setup or the plan of the purchase is broken by its own rule."
    ),
    AlertLevel.WARNING: LevelDescription("Warning", "The picture got worse since the purchase."),
    AlertLevel.NOTICE: LevelDescription("Notice", "Something to know about, not a sign by itself."),
    AlertLevel.PLAN: LevelDescription(
        "Plan event", "The plan of the purchase came to one of its points. This is no bad news."
    ),
}

ACTION_NAMES: dict[ActionKind, str] = {
    ActionKind.KEEP_WATCHING: "Keep watching",
    ActionKind.TAKE_PRECAUTION: "Take a precaution",
    ActionKind.CONSIDER_REDUCING: "Consider reducing",
    ActionKind.CONSIDER_SELLING: "Consider selling",
}


@dataclass(frozen=True)
class Trigger:
    """What can raise an alert.

    Attributes:
        name: What it is called; "{medium}" and "{long}" stand for the lengths of the averages.
        level: How serious it is.
        occurrence: Whether it is a condition or an event.
        action: What it suggests.
        action_text: The suggestion as a sentence.
        stays: Whether an event stays current as long as the position is open. Any other event is
            current for a few sessions only.
        kind: Trouble, or an event of the plan.
        each_counts: Whether every occurrence is an alert of its own. Any other trigger is not
            logged again soon after its last alert (`repeat_after_sessions`).
    """

    name: str
    level: AlertLevel
    occurrence: Occurrence
    action: ActionKind
    action_text: str
    stays: bool = False
    kind: AlertKind = AlertKind.TROUBLE
    each_counts: bool = False


TRIGGERS: dict[TriggerId, Trigger] = {
    TriggerId.INVALIDATION_BROKEN: Trigger(
        "Closed below the invalidation level",
        AlertLevel.SERIOUS,
        Occurrence.EVENT,
        ActionKind.CONSIDER_SELLING,
        "Consider selling: the setup that you bought is no longer valid.",
        stays=True,
    ),
    TriggerId.STOP_REACHED: Trigger(
        "Stop-loss reached",
        AlertLevel.SERIOUS,
        Occurrence.EVENT,
        ActionKind.CONSIDER_SELLING,
        "Consider selling: by the rules of the plan, the trade ends at its stop-loss.",
        stays=True,
    ),
    TriggerId.EXIT_LEVEL_BROKEN: Trigger(
        "Closed below the exit level",
        AlertLevel.SERIOUS,
        Occurrence.EVENT,
        ActionKind.CONSIDER_SELLING,
        "Consider selling: by the rules of the long-term plan, the trade ends after such a close.",
        stays=True,
    ),
    TriggerId.UPTREND_LOST: Trigger(
        "Uptrend lost",
        AlertLevel.SERIOUS,
        Occurrence.CONDITION,
        ActionKind.CONSIDER_REDUCING,
        "Consider reducing the position: the uptrend that it was bought in has ended.",
    ),
    TriggerId.LARGE_FALL: Trigger(
        "Large fall on high volume",
        AlertLevel.SERIOUS,
        Occurrence.EVENT,
        ActionKind.TAKE_PRECAUTION,
        "Consider a precaution: look for the reason of the fall and decide at which price you "
        "would leave.",
        each_counts=True,
    ),
    TriggerId.BELOW_AVERAGE_50: Trigger(
        "Below the {medium}-day average",
        AlertLevel.WARNING,
        Occurrence.CONDITION,
        ActionKind.TAKE_PRECAUTION,
        "Consider a precaution: decide at which price you would leave if the weakness goes on.",
    ),
    TriggerId.BELOW_AVERAGE_200: Trigger(
        "Below the {long}-day average",
        AlertLevel.WARNING,
        Occurrence.CONDITION,
        ActionKind.CONSIDER_REDUCING,
        "Consider reducing the position: the price is below its long-term average.",
    ),
    TriggerId.LONG_TREND_LOST: Trigger(
        "Weekly uptrend lost",
        AlertLevel.WARNING,
        Occurrence.CONDITION,
        ActionKind.TAKE_PRECAUTION,
        "Consider a precaution: decide at which price you would leave, now that the long trend no "
        "longer helps.",
    ),
    TriggerId.RATING_FELL: Trigger(
        "Rating fell sharply",
        AlertLevel.WARNING,
        Occurrence.EVENT,
        ActionKind.KEEP_WATCHING,
        "Consider looking at what changed in the rating, and keep watching.",
    ),
    TriggerId.NEW_WARNING_SIGN: Trigger(
        "New warning sign",
        AlertLevel.WARNING,
        Occurrence.CONDITION,
        ActionKind.KEEP_WATCHING,
        "Consider what followed this sign in the past, and keep watching.",
    ),
    TriggerId.NEWS_NEGATIVE: Trigger(
        "Negative news",
        AlertLevel.WARNING,
        Occurrence.EVENT,
        ActionKind.TAKE_PRECAUTION,
        "Consider a precaution: read the news and decide whether your reason to hold still stands.",
    ),
    TriggerId.EARNINGS_SOON: Trigger(
        "Earnings report soon",
        AlertLevel.NOTICE,
        Occurrence.CONDITION,
        ActionKind.KEEP_WATCHING,
        "Consider whether you want to hold through the report: the price can jump either way.",
    ),
    TriggerId.WEAKER_THAN_INDEX: Trigger(
        "Weaker than the index",
        AlertLevel.NOTICE,
        Occurrence.CONDITION,
        ActionKind.KEEP_WATCHING,
        "Consider whether your reason to hold this stock still stands, and keep watching.",
    ),
    TriggerId.MARKET_TURNED_DOWN: Trigger(
        "Weak market",
        AlertLevel.NOTICE,
        Occurrence.CONDITION,
        ActionKind.TAKE_PRECAUTION,
        "Consider a precaution: be careful with new purchases and look at the levels of what you "
        "hold.",
    ),
    TriggerId.SELL_LEVEL_REACHED: Trigger(
        "Sell level reached",
        AlertLevel.PLAN,
        Occurrence.EVENT,
        ActionKind.CONSIDER_SELLING,
        "Consider selling: the plan's sell level was reached, where its rules take the profit.",
        stays=True,
        kind=AlertKind.PLAN,
    ),
    TriggerId.TIME_LIMIT_PASSED: Trigger(
        "Time limit passed",
        AlertLevel.PLAN,
        Occurrence.EVENT,
        ActionKind.CONSIDER_SELLING,
        "Consider selling: by the rules of the plan, the trade ends at the close of its last "
        "session.",
        stays=True,
        kind=AlertKind.PLAN,
    ),
}


class LargeFallPart(StrEnum):
    """Which part of its rule made a large fall count: its size alone, the usual range, or both."""

    SIZE = "size"
    AVERAGE_RANGES = "average_ranges"
    BOTH = "both"


class FactKind(StrEnum):
    """What sort of value a fact is, so that a screen can format it.

    `percent` and `points` are fractions: 0.05 is 5%, or 5 points of return.
    """

    PRICE = "price"
    PERCENT = "percent"
    POINTS = "points"
    MULTIPLE = "multiple"
    RATING = "rating"
    COUNT = "count"
    DATE = "date"
    NAME = "name"


@dataclass(frozen=True)
class FactDescription:
    """What a fact of an alert is called, and what sort of value it is."""

    name: str
    kind: FactKind


class FactId(StrEnum):
    """The numbers, dates and names that an alert is stored with."""

    LEVEL = "level"
    CLOSE = "close"
    LOW = "low"
    HIGH = "high"
    AVERAGE = "average"
    SESSIONS = "sessions"
    STRATEGY = "strategy"
    BOUGHT_ON = "bought_on"
    FALL = "fall"
    AVERAGE_RANGES = "average_ranges"
    VOLUME_RATIO = "volume_ratio"
    COUNTED_BY = "counted_by"
    RATING = "rating"
    RATING_AT_PURCHASE = "rating_at_purchase"
    RATING_EARLIER = "rating_earlier"
    EARLIER_DATE = "earlier_date"
    SIGN = "sign"
    ADJUSTMENT = "adjustment"
    EARNINGS_DATE = "earnings_date"
    STOCK_CHANGE = "stock_change"
    INDEX_CHANGE = "index_change"
    DIFFERENCE = "difference"
    INDEX = "index"
    SCORE = "score"
    LIMIT = "limit"


FACTS: dict[FactId, FactDescription] = {
    FactId.LEVEL: FactDescription("Level", FactKind.PRICE),
    FactId.CLOSE: FactDescription("Close", FactKind.PRICE),
    FactId.LOW: FactDescription("Low of the day", FactKind.PRICE),
    FactId.HIGH: FactDescription("High of the day", FactKind.PRICE),
    FactId.AVERAGE: FactDescription("Average", FactKind.PRICE),
    FactId.SESSIONS: FactDescription("Sessions", FactKind.COUNT),
    FactId.STRATEGY: FactDescription("Strategy", FactKind.NAME),
    FactId.BOUGHT_ON: FactDescription("Bought on", FactKind.DATE),
    FactId.FALL: FactDescription("Fall in one session", FactKind.PERCENT),
    FactId.AVERAGE_RANGES: FactDescription("Fall in average true ranges", FactKind.MULTIPLE),
    FactId.VOLUME_RATIO: FactDescription("Volume against the usual", FactKind.MULTIPLE),
    FactId.COUNTED_BY: FactDescription("Counted by", FactKind.NAME),
    FactId.RATING: FactDescription("Rating", FactKind.RATING),
    FactId.RATING_AT_PURCHASE: FactDescription("Rating at the purchase", FactKind.RATING),
    FactId.RATING_EARLIER: FactDescription("Earlier rating", FactKind.RATING),
    FactId.EARLIER_DATE: FactDescription("Date of the earlier rating", FactKind.DATE),
    FactId.SIGN: FactDescription("Sign", FactKind.NAME),
    FactId.ADJUSTMENT: FactDescription("Points of the news", FactKind.COUNT),
    FactId.EARNINGS_DATE: FactDescription("Date of the report", FactKind.DATE),
    FactId.STOCK_CHANGE: FactDescription("Change of the stock", FactKind.PERCENT),
    FactId.INDEX_CHANGE: FactDescription("Change of the index", FactKind.PERCENT),
    FactId.DIFFERENCE: FactDescription("Difference to the index", FactKind.POINTS),
    FactId.INDEX: FactDescription("Index", FactKind.NAME),
    FactId.SCORE: FactDescription("Market conditions", FactKind.RATING),
    FactId.LIMIT: FactDescription("Limit", FactKind.RATING),
}
