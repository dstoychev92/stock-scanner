"""What alerts say: their rules, their sentences and the notes that every display must show.

The sentences are built from the stored facts when they are read, so better words also reach the
alerts that are logged already.
"""

from collections.abc import Callable, Collection, Sequence
from datetime import date

from stock_scanner.about import DISCLAIMER
from stock_scanner.alerts.alert import AlertEnd, EndReason, Facts, LoggedAlert
from stock_scanner.alerts.definitions import (
    ACTION_NAMES,
    TRIGGERS,
    AlertLevel,
    FactId,
    LargeFallPart,
    TriggerId,
)
from stock_scanner.config import Settings
from stock_scanner.numeric import rounded
from stock_scanner.plans.rule_texts import money, percent
from stock_scanner.plans.texts import PLAN_NAMES
from stock_scanner.signals.definitions import SIGNALS, WARNINGS
from stock_scanner.strategies import STRATEGIES, Strategy

UPTREND = "T1"
LONG_TREND = "T4"

TITLE = "Alerts"
ACTION_TITLE = "Suggested"
MARKET_NAME = "The whole market"
MARKET_IN_LIST = "the market"

RULES_NOTE = (
    "Alerts are computed by fixed rules from daily closing prices, the scans and what was stored "
    "at your purchase. No AI model takes part. The rules say nothing about whether a price will "
    "go on falling."
)
ACTION_NOTE = f"A suggested action is decision support for you to weigh. {DISCLAIMER}"
ORDERS_NOTE = "The app places no orders and changes none."
NEWEST_PURCHASE_NOTE = (
    "Where a position has several purchases, the rules about what was stored at the purchase and "
    "about the plan look at the newest one. “Since the purchase” is otherwise since the first."
)
AFTER_NOTE = (
    "What the price did after an alert is the change of the close, adjusted for splits and "
    "dividends, from the day on which it happened. For the alert about the market it is that of "
    "the index. It says nothing about what would have happened without the alert."
)
FIGURES_NOTE = (
    "Alerts of the same days and stocks go together, so their number overstates the evidence. An "
    "alert that was logged twice counts once, and one whose records were corrected does not count."
)

NOTHING_HELD_TEXT = "No position is open, so there is nothing to watch."
NOTHING_CHECKED_TEXT = "Nothing was checked: nothing is recorded, or no scan is stored."
NO_ALERTS_TEXT = "There is no current alert."
NO_NEW_ALERTS_TEXT = "There is no current alert that you have not marked as seen."
NO_LOG_TEXT = "No alert has been logged yet."
NOT_YET_TEXT = "not yet"
NO_PRICE_TEXT = "no price"


def scan_note(scan_date: date) -> str:
    """Return as of when alerts are."""
    return f"They are as of the scan of {scan_date}. Later prices are not looked at."


def alert_notes(checked_on: date | None) -> list[str]:
    """Return the notes that every display of alerts must show; the date is that of the scan."""
    dated = [] if checked_on is None else [scan_note(checked_on)]
    return [RULES_NOTE, *dated, ACTION_NOTE, ORDERS_NOTE, NEWEST_PURCHASE_NOTE]


def log_notes(checked_on: date | None) -> list[str]:
    """Return the notes of the log of alerts."""
    return [*alert_notes(checked_on), AFTER_NOTE, FIGURES_NOTE]


def outdated_text(checked_on: date | None, scan_date: date) -> str:
    """Return that the alerts are not those of the newest scan."""
    known = "were never checked" if checked_on is None else f"were last checked for {checked_on}"
    return (
        f"The newest scan is of {scan_date}, but not all positions have been checked with it: some "
        f"{known}. The next scan run checks them again."
    )


def unknown_change_text(is_waiting: bool) -> str:
    """Return why it is not known what the price did after an alert."""
    return NOT_YET_TEXT if is_waiting else NO_PRICE_TEXT


def few_alerts_text(least: int) -> str:
    """Return the mark of figures from too few alerts, as a sentence."""
    return f"Fewer than {least} alerts: too few to judge by."


# The rules


def trigger_name(trigger: TriggerId, settings: Settings) -> str:
    """Return what a trigger is called."""
    signals = settings.signals
    return TRIGGERS[trigger].name.format(medium=signals.sma_medium, long=signals.sma_long)


def rule_text(trigger: TriggerId, settings: Settings) -> str:
    """Return the rule of a trigger as a sentence with the numbers of the settings."""
    own, signals = settings.alerts, settings.signals
    below = (
        "The close is below the {}-day average, after a close above it on the day of the purchase "
        "or later."
    )
    lost = "The sign “{}” was active at the purchase and is not active any more."
    match trigger:
        case TriggerId.INVALIDATION_BROKEN:
            return "The first close below the invalidation level that was stored at the purchase."
        case TriggerId.STOP_REACHED:
            return (
                "The price reached the stop-loss of the plan that the purchase follows, while the "
                "plan is running."
            )
        case TriggerId.EXIT_LEVEL_BROKEN:
            return (
                "The first close below the moving exit level of the long-term plan that "
                "the purchase follows, while the plan is running."
            )
        case TriggerId.UPTREND_LOST:
            return lost.format(SIGNALS[UPTREND].name)
        case TriggerId.LARGE_FALL:
            return (
                "In one session after the day of the purchase, the close fell by at least "
                f"{_number(100 * own.large_fall_min)}% and at least {_number(own.large_fall_atr)} "
                f"average true ranges ({settings.plans.short_term.atr_sessions} sessions), or by "
                f"at least {_number(100 * own.large_fall_always)}% whatever its range, on at "
                f"least {_number(own.high_volume)} times the mean volume of the "
                f"{own.volume_sessions} sessions before."
            )
        case TriggerId.BELOW_AVERAGE_50:
            return below.format(signals.sma_medium)
        case TriggerId.BELOW_AVERAGE_200:
            return below.format(signals.sma_long)
        case TriggerId.LONG_TREND_LOST:
            return lost.format(SIGNALS[LONG_TREND].name)
        case TriggerId.RATING_FELL:
            return (
                "The rating, news included, is at least "
                f"{_number(own.rating_fall_since_purchase)} points lower than at the purchase, or "
                f"at least {_number(own.rating_fall_recent)} points lower than "
                f"{own.recent_sessions} sessions earlier. It is the rating of the strategy that "
                "the purchase follows, else of the one that fitted best then."
            )
        case TriggerId.NEW_WARNING_SIGN:
            return (
                "A warning sign is active that was not active at the purchase. There is one alert "
                "per sign."
            )
        case TriggerId.NEWS_NEGATIVE:
            return (
                "The newest text about the stock, written by an AI model, takes at least "
                f"{-own.news_adjustment} points off the rating because of the news. A sample text "
                "never raises this alert."
            )
        case TriggerId.EARNINGS_SOON:
            return (
                f"The next earnings report is at most {settings.scan.earnings_sessions} sessions "
                "after the scan."
            )
        case TriggerId.WEAKER_THAN_INDEX:
            return (
                f"At least {own.min_sessions_held} sessions after the first purchase, the change "
                "of the price since then is at least "
                f"{_number(100 * own.weaker_than_index)} points lower than that of "
                f"{settings.universe.benchmark}, both without dividends."
            )
        case TriggerId.MARKET_TURNED_DOWN:
            return (
                f"The market conditions number is below {_number(own.market_low)}. There is one "
                "alert for the whole portfolio, while a position is open."
            )
        case TriggerId.SELL_LEVEL_REACHED:
            return (
                "The price reached the sell level of the plan that the purchase follows, while the "
                "plan is running."
            )
        case TriggerId.TIME_LIMIT_PASSED:
            return (
                "The time limit of the plan that the purchase follows passed, while the plan is "
                "running."
            )


def duration_text(trigger: TriggerId, settings: Settings) -> str:
    """Return how long an alert of a trigger is current."""
    entry = TRIGGERS[trigger]
    if entry.stays:
        return "Current as long as the position is open."
    if entry.occurrence == "event":
        text = f"Current for {settings.alerts.event_sessions} sessions after its day."
        if entry.each_counts:
            text += " Each one is an alert of its own, also soon after another."
        return text
    return "Current as long as it holds."


def suggestion_text(trigger: TriggerId) -> str:
    """Return the suggested action as a sentence: its name, a colon and what to think about."""
    entry = TRIGGERS[trigger]
    return f"{ACTION_NAMES[entry.action]}: {entry.action_text}"


# The sentence of an alert


def alert_sentence(alert: LoggedAlert) -> str:
    """Return what happened, with its numbers and dates."""
    return _SENTENCES[alert.trigger](alert.finding.facts, alert.happened_on)


def end_text(end: AlertEnd) -> str:
    """Return since when an alert is over, and why."""
    return {
        EndReason.CONDITION_ENDED: f"Over: it no longer held in the scan of {end.day}.",
        EndReason.AGED: f"Over since {end.day}: an event is current for a few sessions only.",
        EndReason.SOLD: f"Over: no share was held any more from {end.day} on.",
        EndReason.NO_BASIS: f"Over: what it was based on no longer holds, as found on {end.day}.",
    }[end.reason]


def _invalidation(facts: Facts, day: date) -> str:
    return (
        f"Closed at {_price(facts, FactId.CLOSE)} on {day}, below the invalidation level of "
        f"{_price(facts, FactId.LEVEL)} stored at your purchase."
    )


def _exit_level(facts: Facts, day: date) -> str:
    return (
        f"Closed at {_price(facts, FactId.CLOSE)} on {day}, below that day's exit level of the "
        f"long-term plan, {_price(facts, FactId.LEVEL)}."
    )


def _reached(level: str, extreme: str, fact: FactId) -> Callable[[Facts, date], str]:
    def sentence(facts: Facts, day: date) -> str:
        text = (
            f"The {level} of the {_plan(facts)}, {_price(facts, FactId.LEVEL)}, was reached on "
            f"{day}: the {extreme} of the day was {_price(facts, fact)}."
        )
        if facts.get(FactId.BOUGHT_ON) == day.isoformat():
            text += (
                " That was the day of the purchase; daily prices do not say whether it was before "
                "or after it."
            )
        return text

    return sentence


def _sign_lost(sign: str) -> Callable[[Facts, date], str]:
    def sentence(facts: Facts, day: date) -> str:
        return (
            f"The sign “{SIGNALS[sign].name}” was active at your purchase and has not been active "
            f"since {day}."
        )

    return sentence


def _large_fall(facts: Facts, day: date) -> str:
    # A stock that never moved before has no range.
    ranges = ""
    if FactId.AVERAGE_RANGES in facts:
        ranges = f"{_decimal(facts, FactId.AVERAGE_RANGES)} average true ranges, "
    # Alerts from before there was a limit for the size alone counted by the range.
    part = LargeFallPart(facts.get(FactId.COUNTED_BY, LargeFallPart.AVERAGE_RANGES))
    return (
        f"Fell {_percent(facts, FactId.FALL)} on {day}, {ranges}on "
        f"{_decimal(facts, FactId.VOLUME_RATIO)} times the usual volume. {_COUNTED_BY[part]}"
    )


_COUNTED_BY = {
    LargeFallPart.SIZE: "It counts for its size alone, not against the usual range.",
    LargeFallPart.AVERAGE_RANGES: "It counts against the usual range of the stock.",
    LargeFallPart.BOTH: "It counts both for its size and against the usual range of the stock.",
}


def _below_average(facts: Facts, day: date) -> str:
    return (
        f"Closed at {_price(facts, FactId.CLOSE)} on {day}, below the "
        f"{_count(facts, FactId.SESSIONS)}-day average of {_price(facts, FactId.AVERAGE)}, after "
        "closes above it since your purchase."
    )


def _rating_fell(facts: Facts, day: date) -> str:
    rating = f"The {STRATEGIES[Strategy(facts[FactId.STRATEGY])].name.lower()} rating"
    before = []
    if FactId.RATING_AT_PURCHASE in facts:
        before.append(f"{_whole(facts, FactId.RATING_AT_PURCHASE)} at your purchase")
    if FactId.RATING_EARLIER in facts:
        before.append(
            f"{_whole(facts, FactId.RATING_EARLIER)} in the scan of {facts[FactId.EARLIER_DATE]}"
        )
    now = f"{_whole(facts, FactId.RATING)} in the scan of {day}"
    return f"{rating} was {' and '.join(before)}, and {now}."


def _warning_sign(facts: Facts, day: date) -> str:
    name = WARNINGS[str(facts[FactId.SIGN])].name
    return f"The warning sign “{name}” has been active since {day}. It was not at your purchase."


def _news(facts: Facts, day: date) -> str:
    points = -int(_float(facts, FactId.ADJUSTMENT))
    return f"The text about the stock for {day} takes {points} points off because of the news."


def _earnings(facts: Facts, day: date) -> str:
    sessions = _count(facts, FactId.SESSIONS)
    plural = "session" if sessions == "1" else "sessions"
    return (
        f"The next earnings report is expected on {facts[FactId.EARNINGS_DATE]}. It was "
        f"{sessions} {plural} away when this was logged."
    )


def _weaker(facts: Facts, day: date) -> str:
    return (
        f"From {facts[FactId.BOUGHT_ON]}, your first purchase, to {day} the price changed by "
        f"{_percent(facts, FactId.STOCK_CHANGE, signed=True)} and {facts[FactId.INDEX]} by "
        f"{_percent(facts, FactId.INDEX_CHANGE, signed=True)}: "
        f"{_points(facts, FactId.DIFFERENCE)} points weaker."
    )


def _market(facts: Facts, day: date) -> str:
    return (
        f"The market conditions number was {_whole(facts, FactId.SCORE)} in the scan of {day}, "
        f"below the limit of {_number(_float(facts, FactId.LIMIT))}."
    )


def _time_limit(facts: Facts, day: date) -> str:
    return (
        f"The time limit of the {_plan(facts)}, {_count(facts, FactId.SESSIONS)} sessions, passed "
        f"on {day}."
    )


_SENTENCES: dict[TriggerId, Callable[[Facts, date], str]] = {
    TriggerId.INVALIDATION_BROKEN: _invalidation,
    TriggerId.STOP_REACHED: _reached("stop-loss", "low", FactId.LOW),
    TriggerId.EXIT_LEVEL_BROKEN: _exit_level,
    TriggerId.UPTREND_LOST: _sign_lost(UPTREND),
    TriggerId.LARGE_FALL: _large_fall,
    TriggerId.BELOW_AVERAGE_50: _below_average,
    TriggerId.BELOW_AVERAGE_200: _below_average,
    TriggerId.LONG_TREND_LOST: _sign_lost(LONG_TREND),
    TriggerId.RATING_FELL: _rating_fell,
    TriggerId.NEW_WARNING_SIGN: _warning_sign,
    TriggerId.NEWS_NEGATIVE: _news,
    TriggerId.EARNINGS_SOON: _earnings,
    TriggerId.WEAKER_THAN_INDEX: _weaker,
    TriggerId.MARKET_TURNED_DOWN: _market,
    TriggerId.SELL_LEVEL_REACHED: _reached("sell level", "high", FactId.HIGH),
    TriggerId.TIME_LIMIT_PASSED: _time_limit,
}


# Why a rule could not be checked

NO_LEVEL_STORED_TEXT = "No invalidation level was stored with the purchase."
NOT_RATED_THEN_TEXT = "The stock was not rated in the scan that was stored with the purchase."
WARNINGS_UNKNOWN_TEXT = "The warning signs at the purchase are not known."
NO_FITTING_STRATEGY_TEXT = "No strategy was named for the purchase, and none fitted the stock then."
NO_STRATEGY_NAMED_TEXT = "No strategy was named for the purchase, so no plan is followed."
SAMPLE_TEXT = "The newest text about the stock is a sample that no AI model wrote."
NO_WRITTEN_TEXT = "No text about the stock is stored for the scan."
NO_MODEL_TEXT = "No text by an AI model is stored for any of your stocks."
NO_REPORT_DATE_TEXT = "No date of the next earnings report is known."
BROKEN_TEXT = "The records of the stock do not add up, so its position is not known."


def common_reason(reasons: Collection[str]) -> str | None:
    """Return the one reason why a rule could not be checked for several stocks.

    A sample and no text at all are the same to the user: no model wrote about the stock.

    Args:
        reasons: The reason of each stock.

    Returns:
        The reason; None if the stocks have different ones.
    """
    different = set(reasons)
    if different <= {SAMPLE_TEXT, NO_WRITTEN_TEXT}:
        return NO_MODEL_TEXT
    return different.pop() if len(different) == 1 else None


def no_bar_text(scan_date: date) -> str:
    """Return that a stock has no price on the scan date."""
    return f"No price of {scan_date}, the date of the scan, is cached."


def not_rated_text(scan_date: date) -> str:
    """Return that a stock is not rated in the scan."""
    return f"The stock is not rated in the scan of {scan_date}."


def short_history_text(sessions: int) -> str:
    """Return that a stock has too few prices for an average."""
    return f"There are fewer than {sessions} cached prices for the average."


def no_start_price_text(day: date) -> str:
    """Return that there is no price to compare the index with a stock from."""
    return f"No close from {day} or before is cached for the stock and the index."


# What a check did


def report_text(new: Sequence[LoggedAlert], current: int, ended: int) -> str:
    """Return what a check of the alerts found; no price and no ticker."""
    serious = sum(alert.level is AlertLevel.SERIOUS for alert in new)
    return (
        f"Alerts: {len(new)} new ({serious} serious), {ended} over since the last check, "
        f"{current} current."
    )


def check_failed_text(tickers: Sequence[str]) -> str:
    """Return the notice about stocks whose alerts could not be checked."""
    return f"The alerts of {', '.join(tickers)} could not be checked. The next run tries again."


CHECK_FAILED_TEXT = "The alerts of your stocks could not be checked. The next run tries again."


def notification_text(alerts: Sequence[LoggedAlert], *, only_serious: bool) -> str:
    """Return the desktop notification: how many alerts and which stocks, and nothing else.

    Args:
        alerts: The new alerts; not empty.
        only_serious: Whether they are the serious ones only.
    """
    names = dict.fromkeys(alert.ticker or MARKET_IN_LIST for alert in alerts)
    kind = "new serious" if only_serious else "new"
    plural = "alert" if len(alerts) == 1 else "alerts"
    return f"{len(alerts)} {kind} {plural}: {', '.join(names)}"


def _plan(facts: Facts) -> str:
    name = PLAN_NAMES[Strategy(facts[FactId.STRATEGY])]
    return name[0].lower() + name[1:]


def _float(facts: Facts, fact: FactId) -> float:
    return float(facts[fact])


def _price(facts: Facts, fact: FactId) -> str:
    return money(_float(facts, fact))


def _percent(facts: Facts, fact: FactId, *, signed: bool = False) -> str:
    return percent(_float(facts, fact), signed=signed)


def _points(facts: Facts, fact: FactId) -> str:
    return f"{rounded(100 * _float(facts, fact), 1):.1f}"


def _decimal(facts: Facts, fact: FactId) -> str:
    return f"{rounded(_float(facts, fact), 1):.1f}"


def _whole(facts: Facts, fact: FactId) -> str:
    return f"{rounded(_float(facts, fact)):.0f}"


def _count(facts: Facts, fact: FactId) -> str:
    return f"{_float(facts, fact):.0f}"


def _number(value: float) -> str:
    """Write a number of the settings without needless decimals."""
    return f"{rounded(value, 2):g}"
