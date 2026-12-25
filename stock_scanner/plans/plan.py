"""The plan of one stock on one day, as it is shown."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

import numpy as np
import pandas as pd

from stock_scanner.config import Settings
from stock_scanner.numeric import relative_change
from stock_scanner.plans import rule_texts
from stock_scanner.plans.rules import (
    CLOSE,
    HAS_PLAN,
    HIGH,
    LONG_AVERAGE,
    NO_CANDIDATE,
    NO_PLAN_REASONS,
    NoPlanReason,
    StopAdjustment,
    day_values,
    entry_limit,
    exit_level,
    fixed_exit_settings,
    fixed_levels,
    no_plan_reasons,
    stop_candidates,
)
from stock_scanner.strategies import Strategy


class LevelId(StrEnum):
    """The prices that a plan can have; the names of the fields of `Plan` that hold them."""

    BUY_LIMIT = "buy_limit"
    STOP = "stop"
    TARGET = "target"
    EXIT_LEVEL = "exit_level"


@dataclass(frozen=True)
class PlanLevel:
    """One price of a plan.

    Attributes:
        price: In dollars as traded on the day of the plan.
        change: From the reference price, as a fraction.
        rule: Where the price comes from, one or a few plain sentences with the numbers.
    """

    price: float
    change: float
    rule: str


@dataclass(frozen=True)
class Plan:
    """How to act on a stock in the session after a day, by the rules of one strategy.

    Attributes:
        strategy: The strategy.
        day: The day whose close is the reference price; the plan is for the next session.
        reference_price: That close in dollars as traded on the day.
        no_plan: Why there is no plan. Then every level is None.
        no_plan_text: The same as a sentence.
        buy_limit: Buy at up to this price.
        stop: The stop-loss; None for the long-term plan.
        stop_adjustment: How the stop was moved to keep the risk within its bounds.
        target: The sell level; None for the long-term plan.
        target_at_high: Whether the target is an earlier high, not a multiple of the risk.
        exit_level: Only for the long-term plan: sold after a close below this moving level.
        max_sessions: The time limit; None for the long-term plan.
        time_limit_rule: The time limit as a sentence.
        risk: What is lost at the stop-loss or the exit level, as a fraction of the reference.
        reward: What is gained at the target, likewise.
        reward_to_risk: The reward as a multiple of the risk.
    """

    strategy: Strategy
    day: date
    reference_price: float
    no_plan: NoPlanReason | None = None
    no_plan_text: str | None = None
    buy_limit: PlanLevel | None = None
    stop: PlanLevel | None = None
    stop_adjustment: StopAdjustment | None = None
    target: PlanLevel | None = None
    target_at_high: bool = False
    exit_level: PlanLevel | None = None
    max_sessions: int | None = None
    time_limit_rule: str | None = None
    risk: float | None = None
    reward: float | None = None
    reward_to_risk: float | None = None

    @property
    def levels(self) -> dict[LevelId, PlanLevel]:
        """The prices that this plan has, by their id."""
        found = {level: getattr(self, level) for level in LevelId}
        return {level: price for level, price in found.items() if price is not None}


def make_plan(
    strategy: Strategy, bars: pd.DataFrame, settings: Settings, day: date | None = None
) -> Plan:
    """Return the plan of one stock for the session after a day.

    Args:
        strategy: The strategy.
        bars: Adjusted bars with `raw_close`, as `adjusted_bars` returns them; not empty.
        settings: Application settings.
        day: The last closed session; the newest bar if omitted. Later bars are not used.

    Raises:
        KeyError: If the stock has no bar on the day.
    """
    stamp = bars.index[-1] if day is None else pd.Timestamp(day)
    position = bars.index.get_loc(stamp)
    known = day_values(strategy, bars, settings).iloc[[position]]
    # In dollars as traded on the day. On the newest bar of the cache nothing is adjusted yet.
    values = known * (bars["raw_close"].iloc[position] / bars["close"].iloc[position])
    row = values.iloc[0]
    reference = float(row[CLOSE])

    reason = no_plan_reasons(strategy, values, settings.plans)[0]
    if reason != HAS_PLAN:
        no_plan = NO_PLAN_REASONS[reason]
        text = rule_texts.no_plan_text(no_plan, row, settings)
        return Plan(strategy, stamp.date(), reference, no_plan, text)

    limit = entry_limit(strategy, settings.plans)
    buy_limit = _level(
        reference * (1 + limit), reference, rule_texts.buy_limit_text(reference, limit)
    )
    if strategy == Strategy.LONG_TERM:
        price = float(exit_level(values, settings.plans.long_term).iloc[0])
        level = _level(price, reference, rule_texts.exit_level_text(row[LONG_AVERAGE], settings))
        return Plan(
            strategy,
            stamp.date(),
            reference,
            buy_limit=buy_limit,
            exit_level=level,
            risk=-level.change,
        )
    return _fixed_plan(strategy, stamp.date(), values, buy_limit, settings)


def make_plans(
    bars: pd.DataFrame, settings: Settings, day: date | None = None
) -> Mapping[Strategy, Plan]:
    """Return the plans of all strategies for one stock; the arguments are those of `make_plan`."""
    return {strategy: make_plan(strategy, bars, settings, day) for strategy in Strategy}


def _fixed_plan(
    strategy: Strategy, day: date, values: pd.DataFrame, buy_limit: PlanLevel, settings: Settings
) -> Plan:
    """Return a plan with a stop-loss, a sell level and a time limit from one row of values."""
    rules = fixed_exit_settings(strategy, settings.plans)
    assert rules is not None
    row = values.iloc[0]
    reference = float(row[CLOSE])
    levels = fixed_levels(
        np.array([reference]),
        stop_candidates(strategy, values, settings.plans),
        values[HIGH].to_numpy(),
        rules,
    )
    candidate, at_high = int(levels.candidate[0]), bool(levels.at_high[0])
    adjustment = None
    if candidate == NO_CANDIDATE:
        adjustment = StopAdjustment.MIN_RISK
    elif levels.capped[0]:
        adjustment = StopAdjustment.MAX_RISK
    stop_price, target_price = float(levels.stop[0]), float(levels.target[0])
    stop_rule = rule_texts.stop_text(strategy, row, candidate, adjustment, settings)
    target_rule = rule_texts.target_text(
        strategy,
        reference - stop_price,
        at_high=at_high,
        rules=rules,
        year_sessions=settings.signals.breakout.year_high_sessions,
    )
    stop = _level(stop_price, reference, stop_rule)
    target = _level(target_price, reference, target_rule)
    return Plan(
        strategy,
        day,
        reference,
        buy_limit=buy_limit,
        stop=stop,
        stop_adjustment=adjustment,
        target=target,
        target_at_high=at_high,
        max_sessions=rules.max_sessions,
        time_limit_rule=rule_texts.time_limit_text(rules.max_sessions),
        risk=-stop.change,
        reward=target.change,
        reward_to_risk=target.change / -stop.change,
    )


def _level(price: float, reference: float, rule: str) -> PlanLevel:
    return PlanLevel(price, relative_change(reference, price), rule)
