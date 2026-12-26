"""One function per trigger. Each looks at the facts of one position and finds what happened.

The thresholds are in `[alerts]` and were fixed before the rules were first run on real prices. No
rule looks at anything after the scan date: `position.py` cuts it off.
"""

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd

from stock_scanner.alerts import texts
from stock_scanner.alerts.alert import CheckedRule, Fact, Finding
from stock_scanner.alerts.definitions import FactId, LargeFallPart, TriggerId
from stock_scanner.alerts.position import PositionFacts
from stock_scanner.alerts.texts import LONG_TREND, UPTREND
from stock_scanner.config import Settings
from stock_scanner.explain.selection import SAMPLE_PROVIDER
from stock_scanner.indicators import average_true_range, usual_volume
from stock_scanner.numeric import relative_change, without_rounding_errors
from stock_scanner.plans.simulation import ExitReason
from stock_scanner.portfolio.snapshot import SnapshotState
from stock_scanner.signals.definitions import (
    TICKER_WARNINGS,
    UNIVERSE_WARNING,
    WARNINGS,
)
from stock_scanner.strategies import Strategy

Rule = Callable[[PositionFacts, Settings], CheckedRule]

_NOTHING = CheckedRule()


def check_rules(facts: PositionFacts, settings: Settings) -> dict[TriggerId, CheckedRule]:
    """Return what came of every rule about a position."""
    return {trigger: rule(facts, settings) for trigger, rule in _RULES.items()}


def invalidation_broken(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look for the first close below the invalidation level stored at the purchase."""
    level = facts.level
    if level is None:
        return CheckedRule(not_checked=texts.NO_LEVEL_STORED_TEXT)
    if level.closed_below_on is None:
        return _NOTHING
    close = _traded(facts, level.closed_below_on, "close")
    return _found(
        TriggerId.INVALIDATION_BROKEN,
        level.closed_below_on,
        {FactId.LEVEL: level.price, FactId.CLOSE: close},
        purchase_id=_purchase_id(facts),
    )


def stop_reached(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look for the day on which the stop-loss of the plan was reached."""
    return _of_plan(
        facts,
        TriggerId.STOP_REACHED,
        ExitReason.STOP,
        lambda plan: (plan.stop_reached_on, plan.stop),
        {FactId.LOW: "low"},
    )


def exit_level_broken(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look for the first close below the moving exit level of the long-term plan."""
    return _of_plan(
        facts,
        TriggerId.EXIT_LEVEL_BROKEN,
        ExitReason.MOVING_EXIT,
        lambda plan: (plan.closed_below_on, plan.level_closed_below),
        {FactId.CLOSE: "close"},
    )


def sell_level_reached(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look for the day on which the sell level of the plan was reached."""
    return _of_plan(
        facts,
        TriggerId.SELL_LEVEL_REACHED,
        ExitReason.TARGET,
        lambda plan: (plan.target_reached_on, plan.target),
        {FactId.HIGH: "high"},
    )


def time_limit_passed(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look for the day on which the time limit of the plan passed."""
    found = _of_plan(
        facts,
        TriggerId.TIME_LIMIT_PASSED,
        ExitReason.TIME_LIMIT,
        lambda plan: (plan.time_limit_on, None),
        {},
    )
    if not found.findings:
        return found
    assert facts.plan is not None and facts.plan.max_sessions is not None
    [finding] = found.findings
    sessions = {FactId.SESSIONS: facts.plan.max_sessions}
    return CheckedRule((replace(finding, facts={**finding.facts, **sessions}),))


def uptrend_lost(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look whether the uptrend sign of the purchase is off."""
    return _sign_lost(facts, TriggerId.UPTREND_LOST, UPTREND)


def long_trend_lost(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look whether the weekly uptrend sign of the purchase is off."""
    return _sign_lost(facts, TriggerId.LONG_TREND_LOST, LONG_TREND)


def large_fall(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look for large one-day falls on high volume after the day of the first purchase.

    A fall is large by the usual range of the stock, or by its size alone.
    """
    own, bars = settings.alerts, facts.bars
    before = bars["close"].shift(1)
    atr = average_true_range(bars, settings.plans.short_term.atr_sessions).shift(1)
    figures = pd.DataFrame(
        {
            FactId.FALL: without_rounding_errors(-relative_change(before, bars["close"])),
            FactId.AVERAGE_RANGES: without_rounding_errors((before - bars["close"]) / atr),
            FactId.VOLUME_RATIO: without_rounding_errors(
                bars["volume"] / usual_volume(bars["volume"], own.volume_sessions)
            ),
        }
    )
    # Prices or a volume that never move give no measure of what is large.
    figures = figures.replace([np.inf, -np.inf], np.nan)
    by_range = figures[FactId.AVERAGE_RANGES] >= own.large_fall_atr
    by_size = figures[FactId.FALL] >= own.large_fall_always
    falls = figures[
        (figures[FactId.FALL] >= own.large_fall_min)
        & (by_range | by_size)
        & (figures[FactId.VOLUME_RATIO] >= own.high_volume)
        & (figures.index > pd.Timestamp(facts.opened_on))
    ]

    def counted_by(day: pd.Timestamp) -> LargeFallPart:
        if by_range[day] and by_size[day]:
            return LargeFallPart.BOTH
        return LargeFallPart.SIZE if by_size[day] else LargeFallPart.AVERAGE_RANGES

    return CheckedRule(
        tuple(
            Finding(
                TriggerId.LARGE_FALL,
                day.date(),
                {
                    **{FactId(name): float(value) for name, value in row.dropna().items()},
                    FactId.COUNTED_BY: counted_by(day),
                },
            )
            for day, row in falls.iterrows()
        )
    )


def below_average_50(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look whether the close is below the medium average, after one above it since the purchase."""
    return _below_average(
        facts, TriggerId.BELOW_AVERAGE_50, "sma50", settings.signals.sma_medium, settings
    )


def below_average_200(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look whether the close is below the long average, after one above it since the purchase."""
    return _below_average(
        facts, TriggerId.BELOW_AVERAGE_200, "sma200", settings.signals.sma_long, settings
    )


def rating_fell(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look since which scan the rating has been much lower than at the purchase or shortly before.

    Scans up to the one that was stored with the purchase do not count: the user has seen them.
    """
    snapshot, own = facts.snapshot, settings.alerts
    if snapshot.state is not SnapshotState.RATED or snapshot.scan_date is None:
        return CheckedRule(not_checked=texts.NOT_RATED_THEN_TEXT)
    strategy = _strategy(facts)
    if strategy is None:
        return CheckedRule(not_checked=texts.NO_FITTING_STRATEGY_TEXT)
    ratings = {
        day: own_ratings[strategy]
        for day, own_ratings in facts.scans.ratings.items()
        if strategy in own_ratings
    }
    if facts.scan_date not in ratings:
        return CheckedRule(not_checked=texts.not_rated_text(facts.scan_date))
    then = snapshot.ratings[strategy].final

    def fall_on(day: date) -> dict[FactId, Fact] | None:
        found: dict[FactId, Fact] = {}
        rating = ratings[day]
        if _at_least(then - rating, own.rating_fall_since_purchase):
            found[FactId.RATING_AT_PURCHASE] = then
        earlier_day = facts.calendar.session_before(day, own.recent_sessions)
        earlier = ratings.get(earlier_day)
        if earlier is not None and _at_least(earlier - rating, own.rating_fall_recent):
            found[FactId.RATING_EARLIER] = earlier
            found[FactId.EARLIER_DATE] = earlier_day.isoformat()
        return {FactId.STRATEGY: strategy, FactId.RATING: rating, **found} if found else None

    first: tuple[date, dict[FactId, Fact]] | None = None
    for day in sorted((day for day in ratings if day > snapshot.scan_date), reverse=True):
        fall = fall_on(day)
        if fall is None:
            break
        first = day, fall
    return _NOTHING if first is None else _found(TriggerId.RATING_FELL, *first)


def new_warning_sign(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look for active warning signs that were not active at the purchase."""
    known, seen_on = facts.snapshot.warnings, facts.snapshot.scan_date
    if known is None or seen_on is None:
        return CheckedRule(not_checked=texts.WARNINGS_UNKNOWN_TEXT)
    since: dict[str, date | None] = {}
    not_checked = None
    if facts.has_price:
        for sign in TICKER_WARNINGS:
            since[sign] = _start_of_stretch(_after(facts.signals.warnings[sign], seen_on))
    else:
        not_checked = texts.no_bar_text(facts.scan_date)
    # It compares the stock with all others, so only the scans know it.
    scans = facts.scans.warnings
    if facts.scan_date in scans:
        days = pd.DatetimeIndex(sorted(scans))
        active = pd.Series([UNIVERSE_WARNING in scans[day.date()] for day in days], index=days)
        since[UNIVERSE_WARNING] = _start_of_stretch(_after(active, seen_on))
    else:
        not_checked = not_checked or texts.not_rated_text(facts.scan_date)
    return CheckedRule(
        tuple(
            Finding(TriggerId.NEW_WARNING_SIGN, start, {FactId.SIGN: sign}, sign=sign)
            for sign in WARNINGS
            if sign not in known and (start := since.get(sign)) is not None
        ),
        not_checked,
    )


def news_negative(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look whether a model takes many points off the rating because of the news."""
    text = facts.scans.assessment
    if text is None or text.explanation is None:
        return CheckedRule(not_checked=texts.NO_WRITTEN_TEXT)
    if text.provider == SAMPLE_PROVIDER:
        return CheckedRule(not_checked=texts.SAMPLE_TEXT)
    strategy = _strategy(facts)
    adjusted = None if strategy is None else text.explanation.ratings.get(strategy)
    points = text.explanation.news_adjustment.points if adjusted is None else adjusted.adjustment
    if points > settings.alerts.news_adjustment:
        return _NOTHING
    return _found(TriggerId.NEWS_NEGATIVE, facts.scan_date, {FactId.ADJUSTMENT: points})


def earnings_soon(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look whether the next earnings report is soon, by the flag of the scans."""
    report = facts.scans.earnings
    if report is None or report.date is None or report.sessions is None:
        return CheckedRule(not_checked=texts.NO_REPORT_DATE_TEXT)
    if not report.soon:
        return _NOTHING
    first = facts.calendar.session_before(report.date, settings.scan.earnings_sessions)
    # A purchase can be younger than the scan.
    start = min(max(first, facts.opened_on), facts.scan_date)
    return _found(
        TriggerId.EARNINGS_SOON,
        facts.calendar.sessions_between(start, facts.scan_date)[0],
        {FactId.EARNINGS_DATE: report.date.isoformat(), FactId.SESSIONS: report.sessions},
    )


def weaker_than_index(facts: PositionFacts, settings: Settings) -> CheckedRule:
    """Look whether the price did much worse than the index since the first purchase."""
    if not facts.has_price:
        return CheckedRule(not_checked=texts.no_bar_text(facts.scan_date))
    own = settings.alerts
    index = facts.index_closes.reindex(facts.closes.index, method="ffill")
    # The close of the day of the purchase, or the last one before it.
    start = int(facts.closes.index.searchsorted(pd.Timestamp(facts.opened_on), side="right")) - 1
    if start < 0 or pd.isna(index.iloc[start]):
        return CheckedRule(not_checked=texts.no_start_price_text(facts.opened_on))
    stock_change = relative_change(facts.closes.iloc[start], facts.closes.iloc[start:])
    index_change = relative_change(index.iloc[start], index.iloc[start:])
    behind = without_rounding_errors(index_change - stock_change)
    weaker = (behind >= own.weaker_than_index).iloc[own.min_sessions_held :]
    day = _start_of_stretch(weaker)
    if day is None:
        return _NOTHING
    at = pd.Timestamp(day)
    return _found(
        TriggerId.WEAKER_THAN_INDEX,
        day,
        {
            FactId.BOUGHT_ON: facts.opened_on.isoformat(),
            FactId.STOCK_CHANGE: float(stock_change[at]),
            FactId.INDEX_CHANGE: float(index_change[at]),
            FactId.DIFFERENCE: float(behind[at]),
            FactId.INDEX: settings.universe.benchmark,
        },
    )


def market_turned_down(scores: Mapping[date, float], settings: Settings) -> CheckedRule:
    """Look since which scan the market conditions number has been below its limit.

    Args:
        scores: The number by scan date, up to the newest scan.
        settings: Application settings.
    """
    limit = settings.alerts.market_low
    first = None
    for day in sorted(scores, reverse=True):
        if not without_rounding_errors(scores[day]) < limit:
            break
        first = day
    if first is None:
        return _NOTHING
    facts: dict[FactId, Fact] = {FactId.SCORE: scores[first], FactId.LIMIT: limit}
    return _found(TriggerId.MARKET_TURNED_DOWN, first, facts)


_RULES: dict[TriggerId, Rule] = {
    TriggerId.INVALIDATION_BROKEN: invalidation_broken,
    TriggerId.STOP_REACHED: stop_reached,
    TriggerId.EXIT_LEVEL_BROKEN: exit_level_broken,
    TriggerId.UPTREND_LOST: uptrend_lost,
    TriggerId.LARGE_FALL: large_fall,
    TriggerId.BELOW_AVERAGE_50: below_average_50,
    TriggerId.BELOW_AVERAGE_200: below_average_200,
    TriggerId.LONG_TREND_LOST: long_trend_lost,
    TriggerId.RATING_FELL: rating_fell,
    TriggerId.NEW_WARNING_SIGN: new_warning_sign,
    TriggerId.NEWS_NEGATIVE: news_negative,
    TriggerId.EARNINGS_SOON: earnings_soon,
    TriggerId.WEAKER_THAN_INDEX: weaker_than_index,
    TriggerId.SELL_LEVEL_REACHED: sell_level_reached,
    TriggerId.TIME_LIMIT_PASSED: time_limit_passed,
}


def _found(
    trigger: TriggerId, day: date, values: Mapping[FactId, Fact], *, purchase_id: int | None = None
) -> CheckedRule:
    return CheckedRule((Finding(trigger, day, values, purchase_id=purchase_id),))


def _purchase_id(facts: PositionFacts) -> int:
    return facts.purchase.transaction.id


def _strategy(facts: PositionFacts) -> Strategy | None:
    """Return the strategy that the purchase follows, else the one that fitted best then."""
    return facts.snapshot.strategy or facts.snapshot.best_strategy


def _at_least(value: float, limit: float) -> bool:
    return bool(without_rounding_errors(value) >= limit)


def _traded(facts: PositionFacts, day: date, column: str) -> float:
    return float(facts.traded.at[pd.Timestamp(day), column])


def _of_plan(
    facts: PositionFacts,
    trigger: TriggerId,
    ending: ExitReason,
    event: Callable[..., tuple[date | None, float | None]],
    prices: Mapping[FactId, str],
) -> CheckedRule:
    """Look for the event that ended the plan of the newest purchase.

    What a level or the time limit would have done after the end is no event of the plan.

    Args:
        facts: The position.
        trigger: The rule.
        ending: The end of a plan that the rule is about.
        event: Returns the day of the event and its level from the status of the plan.
        prices: Which prices of that day belong to the facts, by the column of the bars.
    """
    plan = facts.plan
    if plan is None:
        return CheckedRule(not_checked=texts.NO_STRATEGY_NAMED_TEXT)
    if plan.problem is not None:
        return CheckedRule(not_checked=plan.problem)
    day, level = event(plan)
    # The sale after a close below a moving level is at the next open, so that a plan is still
    # running on the day of the close. No other event can end it before.
    has_ended_so = plan.ended_by is ending or ending is ExitReason.MOVING_EXIT
    if day is None or not has_ended_so:
        return _NOTHING
    values: dict[FactId, Fact] = {
        FactId.STRATEGY: plan.strategy,
        FactId.BOUGHT_ON: facts.purchase.transaction.day.isoformat(),
        **{fact: _traded(facts, day, column) for fact, column in prices.items()},
    }
    if level is not None:
        values[FactId.LEVEL] = level
    return _found(trigger, day, values, purchase_id=_purchase_id(facts))


def _sign_lost(facts: PositionFacts, trigger: TriggerId, sign: str) -> CheckedRule:
    """Look since when a sign that was active at the purchase has been off."""
    snapshot = facts.snapshot
    if snapshot.state is not SnapshotState.RATED or snapshot.scan_date is None:
        return CheckedRule(not_checked=texts.NOT_RATED_THEN_TEXT)
    if sign not in snapshot.signals:
        return _NOTHING
    if not facts.has_price:
        return CheckedRule(not_checked=texts.no_bar_text(facts.scan_date))
    day = _start_of_stretch(~_after(facts.signals.active[sign], snapshot.scan_date))
    return _NOTHING if day is None else _found(trigger, day, {FactId.SIGN: sign})


def _below_average(
    facts: PositionFacts, trigger: TriggerId, column: str, sessions: int, settings: Settings
) -> CheckedRule:
    if not facts.has_price:
        return CheckedRule(not_checked=texts.no_bar_text(facts.scan_date))
    close, average = facts.bars["close"], facts.signals.details[column]
    if pd.isna(average.iloc[-1]):
        return CheckedRule(not_checked=texts.short_history_text(sessions))
    distance = without_rounding_errors(close - average).loc[pd.Timestamp(facts.opened_on) :]
    day = _start_of_stretch(distance < 0)
    if day is None or not (distance > 0).any():
        return _NOTHING
    at = pd.Timestamp(day)
    # In dollars of the day, not lowered by later dividends.
    in_dollars = float(facts.closes[at] / close[at])
    return _found(
        trigger,
        day,
        {
            FactId.CLOSE: float(facts.closes[at]),
            FactId.AVERAGE: float(average[at]) * in_dollars,
            FactId.SESSIONS: sessions,
        },
    )


def _after(values: pd.Series, day: date) -> pd.Series:
    return values.loc[values.index > pd.Timestamp(day)]


def _start_of_stretch(holds: pd.Series) -> date | None:
    """Return the first day of the stretch in which something holds to the end; None if not."""
    if holds.empty or not holds.iloc[-1]:
        return None
    others = (~holds).to_numpy().nonzero()[0]
    return holds.index[others[-1] + 1 if len(others) else 0].date()
