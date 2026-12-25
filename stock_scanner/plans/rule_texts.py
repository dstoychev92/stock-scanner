"""The rules of the plans in plain sentences with their numbers, and how these are written."""

import pandas as pd

from stock_scanner.config import FixedExitPlanSettings, Settings
from stock_scanner.numeric import rounded
from stock_scanner.plans.rules import (
    AVERAGE_RANGE,
    CLOSE,
    LONG_AVERAGE,
    LOW_SINCE_SWING_LOW,
    MEDIUM_AVERAGE,
    RECENT_LOW,
    NoPlanReason,
    StopAdjustment,
)
from stock_scanner.strategies import Strategy

_MONEY_DECIMALS = 2
_PERCENT_DECIMALS = 1


def money(price: float) -> str:
    """Write a price: 1,234.50."""
    return f"{rounded(price, _MONEY_DECIMALS):,.{_MONEY_DECIMALS}f}"


def percent(fraction: float, *, signed: bool = False, decimals: int = _PERCENT_DECIMALS) -> str:
    """Write a fraction in percent: 0.021 is 2.1%, or +2.1% if signed."""
    return f"{rounded(100 * fraction, decimals):{'+' if signed else ''}.{decimals}f}%"


def _setting(fraction: float) -> str:
    """Write a share from the settings without needless decimals: 0.02 is 2%."""
    return f"{rounded(100 * fraction, 2):g}%"


def buy_limit_text(reference: float, limit: float) -> str:
    """Return the rule of the buy limit."""
    return (
        f"Buy at up to this price in the next session: {_setting(limit)} above the last close, "
        f"{money(reference)}. If the stock opens higher, do not buy."
    )


def stop_text(
    strategy: Strategy,
    values: pd.Series,
    candidate: int,
    adjustment: StopAdjustment | None,
    settings: Settings,
) -> str:
    """Return the rule of the stop-loss.

    Args:
        strategy: The short- or the medium-term strategy.
        values: The row of `day_values` of the plan.
        candidate: The position of the candidate that is used; ignored if none is.
        adjustment: How the stop was moved.
        settings: Application settings.
    """
    if strategy == Strategy.SHORT_TERM:
        return _short_stop_text(values, adjustment, settings)
    medium = settings.plans.medium_term
    reference = money(values[CLOSE])
    average = f"{settings.signals.sma_medium}-day average"
    if adjustment == StopAdjustment.MIN_RISK:
        return (
            f"{_setting(medium.min_risk)} below the last close, {reference}: neither the "
            f"{average}, {money(values[MEDIUM_AVERAGE])}, nor {_swing_low_text(values)} is far "
            "enough below it."
        )
    rule = [
        f"{_setting(medium.average_buffer)} below the {average}, {money(values[MEDIUM_AVERAGE])}",
        f"{_setting(medium.low_buffer)} below the lowest low since the last swing low, "
        f"{money(values[LOW_SINCE_SWING_LOW])}",
    ][candidate]
    if adjustment == StopAdjustment.MAX_RISK:
        return (
            f"{rule}, would be further away than the largest risk allowed. So it is "
            f"{_setting(medium.max_risk)} below the last close, {reference}."
        )
    return f"{rule}."


def _swing_low_text(values: pd.Series) -> str:
    low = values[LOW_SINCE_SWING_LOW]
    if pd.isna(low):
        return "any swing low"
    return f"the lowest low since the last swing low, {money(low)},"


def _short_stop_text(
    values: pd.Series, adjustment: StopAdjustment | None, settings: Settings
) -> str:
    short = settings.plans.short_term
    rule = (
        f"The lowest low of the last {short.stop_low_sessions} sessions, "
        f"{money(values[RECENT_LOW])}, less {short.stop_buffer_atr:g} times the average daily "
        f"range of {short.atr_sessions} sessions, {money(values[AVERAGE_RANGE])}"
    )
    reference = money(values[CLOSE])
    if adjustment == StopAdjustment.MIN_RISK:
        return (
            f"{rule}, would be closer than the smallest risk allowed. So it is "
            f"{_setting(short.min_risk)} below the last close, {reference}."
        )
    if adjustment == StopAdjustment.MAX_RISK:
        return (
            f"{rule}, would be further away than the largest risk allowed. So it is "
            f"{_setting(short.max_risk)} below the last close, {reference}."
        )
    return f"{rule}."


def target_text(
    strategy: Strategy,
    risk: float,
    *,
    at_high: bool,
    rules: FixedExitPlanSettings,
    year_sessions: int,
) -> str:
    """Return the rule of the sell level.

    Args:
        strategy: The short- or the medium-term strategy.
        risk: The distance from the last close to the stop-loss in dollars.
        at_high: Whether the target is the earlier high.
        rules: The rules of the strategy.
        year_sessions: How many sessions the highest close of a year covers.
    """
    if not at_high:
        return f"{rules.target_r:g} times the risk of {money(risk)} above the last close."
    high = {
        Strategy.SHORT_TERM: "The last swing high",
        Strategy.MEDIUM_TERM: f"The highest close of the last {year_sessions} sessions",
    }[strategy]
    return (
        f"{high}, because it comes before {rules.target_r:g} times the risk of {money(risk)} "
        "above the last close."
    )


def time_limit_text(sessions: int) -> str:
    """Return the rule of the time limit."""
    return (
        f"If neither level is reached, sell at the close of session {sessions}, "
        "the day of buying counted as the first."
    )


def exit_level_text(average: float, settings: Settings) -> str:
    """Return the rule of the moving exit level of the long-term plan."""
    return (
        f"{_setting(settings.plans.long_term.exit_buffer)} below the "
        f"{settings.signals.sma_long}-day average, {money(average)}. After the first close below "
        "it, sell at the next open. The level moves with the average, so look it up every day. "
        "This is no stop-loss order: a gap can cost more than the risk shown."
    )


def no_plan_text(reason: NoPlanReason, values: pd.Series, settings: Settings) -> str:
    """Return why there is no plan, as a sentence."""
    if reason == NoPlanReason.SHORT_HISTORY:
        return "No plan: the price history is too short for its levels."
    average = f"{settings.signals.sma_long}-day average, {money(values[LONG_AVERAGE])}"
    if reason == NoPlanReason.BELOW_LONG_AVERAGE:
        # Less than a cent apart, both prices read the same.
        same = money(values[CLOSE]) == money(values[LONG_AVERAGE])
        below = "less than a cent below" if same else "below"
        return (
            f"No plan: the stock is not in a long-term uptrend. Its close, {money(values[CLOSE])}, "
            f"is {below} the {average}."
        )
    return (
        f"No plan: the stock is too far above its long-term average; wait. Its close, "
        f"{money(values[CLOSE])}, is {percent(values[CLOSE] / values[LONG_AVERAGE] - 1)} above "
        f"the {average}; the limit is {_setting(settings.plans.long_term.max_stretch)}."
    )
