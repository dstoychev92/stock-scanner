"""The rules of the plans: every level, computed for many days at once.

The plan on the screen and the simulation both take their levels from here. A value on a day
uses only bars up to that day. All prices are adjusted ones.
"""

from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd

from stock_scanner import indicators
from stock_scanner.config import (
    FixedExitPlanSettings,
    LongTermPlanSettings,
    PlanSettings,
    Settings,
)
from stock_scanner.numeric import without_rounding_errors

HAS_PLAN = -1
NO_CANDIDATE = -1


class PlanId(StrEnum):
    """The strategies that have a plan."""

    SHORT_TERM = "short_term"
    MEDIUM_TERM = "medium_term"
    LONG_TERM = "long_term"


class NoPlanReason(StrEnum):
    """Why there is no plan for a stock on a day."""

    SHORT_HISTORY = "short_history"
    BELOW_LONG_AVERAGE = "below_long_average"
    TOO_STRETCHED = "too_stretched"


class StopAdjustment(StrEnum):
    """How a stop-loss was moved to keep the risk within its bounds."""

    MIN_RISK = "min_risk"
    MAX_RISK = "max_risk"


NO_PLAN_REASONS = list(NoPlanReason)

# What each plan is made of. The stop candidates of a plan are made from the columns after the
# close, in this order.
CLOSE = "close"
RECENT_LOW = "recent_low"
AVERAGE_RANGE = "average_range"
MEDIUM_AVERAGE = "medium_average"
LOW_SINCE_SWING_LOW = "low_since_swing_low"
LONG_AVERAGE = "long_average"
HIGH = "high"


@dataclass(frozen=True)
class FixedLevels:
    """Stop-loss and sell level of some trades. Aligned arrays, one entry per trade.

    Attributes:
        stop: The stop-loss.
        target: The sell level.
        candidate: Which of the `stop_candidates` the stop comes from, `NO_CANDIDATE` if none
            is far enough below the entry and the smallest allowed risk counts instead.
        capped: Whether the stop was moved up to the largest allowed risk.
        at_high: Whether the target is the earlier high instead of a multiple of the risk.
    """

    stop: np.ndarray
    target: np.ndarray
    candidate: np.ndarray
    capped: np.ndarray
    at_high: np.ndarray


def fixed_exit_settings(plan_id: PlanId, plans: PlanSettings) -> FixedExitPlanSettings | None:
    """Return the settings of a plan with a stop-loss and a sell level; None for the others."""
    return {
        PlanId.SHORT_TERM: plans.short_term,
        PlanId.MEDIUM_TERM: plans.medium_term,
        PlanId.LONG_TERM: None,
    }[plan_id]


def entry_limit(plan_id: PlanId, plans: PlanSettings) -> float:
    """Return how far above the last close a plan still buys, as a fraction."""
    return (fixed_exit_settings(plan_id, plans) or plans.long_term).entry_limit


def day_values(plan_id: PlanId, bars: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """Return the values that a plan is made of, for every day of one stock.

    Args:
        plan_id: The strategy.
        bars: Adjusted bars, oldest first.
        settings: Application settings.

    Returns:
        A frame on the dates of the bars, NaN where the history is too short. `high` is the
        earlier high that can take the place of the sell level: the last confirmed swing high
        for the short term, the highest close of a year, the day included, for the medium term.
    """
    signals, plans = settings.signals, settings.plans
    close, low = bars["close"], bars["low"]
    match plan_id:
        case PlanId.SHORT_TERM:
            swing_highs = indicators.confirmed_swing_highs(bars["high"], signals.swing_side_bars)
            short = plans.short_term
            columns = {
                RECENT_LOW: low.rolling(short.stop_low_sessions).min(),
                AVERAGE_RANGE: indicators.average_true_range(bars, short.atr_sessions),
                HIGH: swing_highs["price"],
            }
        case PlanId.MEDIUM_TERM:
            swing_lows = indicators.confirmed_swing_lows(low, signals.swing_side_bars)
            columns = {
                MEDIUM_AVERAGE: indicators.simple_moving_average(close, signals.sma_medium),
                LOW_SINCE_SWING_LOW: indicators.lowest_since_swing_low(low, swing_lows),
                HIGH: close.rolling(signals.breakout.year_high_sessions).max(),
            }
        case PlanId.LONG_TERM:
            columns = {LONG_AVERAGE: indicators.simple_moving_average(close, signals.sma_long)}
    return pd.DataFrame({CLOSE: close, **columns})


def stop_candidates(plan_id: PlanId, values: pd.DataFrame, plans: PlanSettings) -> np.ndarray:
    """Return the prices that the stop-loss of a plan can come from, days x candidates.

    Args:
        plan_id: The short- or the medium-term strategy.
        values: Rows of `day_values`.
        plans: The rules.
    """
    if plan_id == PlanId.SHORT_TERM:
        buffer = plans.short_term.stop_buffer_atr * values[AVERAGE_RANGE]
        return (values[RECENT_LOW] - buffer).to_numpy()[:, None]
    medium = plans.medium_term
    return np.column_stack(
        [
            values[MEDIUM_AVERAGE] * (1 - medium.average_buffer),
            values[LOW_SINCE_SWING_LOW] * (1 - medium.low_buffer),
        ]
    )


def exit_level(values: pd.DataFrame, rules: LongTermPlanSettings) -> pd.Series:
    """Return per day the level of the long-term plan: a close below it ends the trade."""
    return values[LONG_AVERAGE] * (1 - rules.exit_buffer)


def no_plan_reasons(plan_id: PlanId, values: pd.DataFrame, plans: PlanSettings) -> np.ndarray:
    """Return per day why there is no plan: a position in `NO_PLAN_REASONS`, or `HAS_PLAN`.

    A missing swing point or a year that is not complete does not prevent a plan: that level is
    left out.
    """
    needed = {
        PlanId.SHORT_TERM: [RECENT_LOW, AVERAGE_RANGE],
        PlanId.MEDIUM_TERM: [MEDIUM_AVERAGE],
        PlanId.LONG_TERM: [LONG_AVERAGE],
    }[plan_id]
    reasons = np.full(len(values), HAS_PLAN)
    if plan_id == PlanId.LONG_TERM:
        stretch = without_rounding_errors((values[CLOSE] / values[LONG_AVERAGE] - 1).to_numpy())
        reasons[stretch < 0] = NO_PLAN_REASONS.index(NoPlanReason.BELOW_LONG_AVERAGE)
        reasons[stretch > plans.long_term.max_stretch] = NO_PLAN_REASONS.index(
            NoPlanReason.TOO_STRETCHED
        )
    missing = values[needed].isna().any(axis=1).to_numpy()
    reasons[missing] = NO_PLAN_REASONS.index(NoPlanReason.SHORT_HISTORY)
    return reasons


def fixed_levels(
    entry: np.ndarray, candidates: np.ndarray, high: np.ndarray, rules: FixedExitPlanSettings
) -> FixedLevels:
    """Return stop-loss and sell level for some entry prices.

    The stop is the highest candidate that is at least the smallest risk below the entry; without
    one it is exactly that far below. It is never further away than the largest risk. The target
    is a multiple of the risk above the entry, or the earlier high if that comes first and is far
    enough away.

    Args:
        entry: The prices paid, or the last close for a plan that is shown.
        candidates: The `stop_candidates` of each trade, trades x candidates. NaN is left out.
        high: The earlier high of each trade; NaN if there is none.
        rules: The rules of the strategy.
    """
    distances = without_rounding_errors(1 - candidates / entry[:, None])
    # A candidate that does not count gets a distance that no other one exceeds.
    distances = np.where(distances >= rules.min_risk, distances, np.inf)
    nearest = distances.argmin(axis=1)
    rows = np.arange(len(entry))
    distance = distances[rows, nearest]
    found = np.isfinite(distance)
    capped = found & (distance > rules.max_risk)
    stop = np.where(found, candidates[rows, nearest], entry * (1 - rules.min_risk))
    stop = np.where(capped, entry * (1 - rules.max_risk), stop)

    risk = entry - stop
    multiple = without_rounding_errors((high - entry) / risk)
    at_high = (multiple >= rules.min_target_r) & (multiple < rules.target_r)
    return FixedLevels(
        stop=stop,
        target=np.where(at_high, high, entry + rules.target_r * risk),
        candidate=np.where(found, nearest, NO_CANDIDATE),
        capped=capped,
        at_high=at_high,
    )


def within_limit(price: np.ndarray, reference: np.ndarray, limit: float) -> np.ndarray:
    """Return whether prices are at or below the buy limit for their reference prices."""
    return without_rounding_errors(price / reference - 1) <= limit
