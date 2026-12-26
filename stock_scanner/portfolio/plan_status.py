"""Where the levels of a purchase stand: what the price has reached since.

The plan of a named strategy follows the rules of its test (`plans/`): it is made after the close
of the session before the purchase, the stop-loss and the sell level are set from the price that was
paid, and the same functions decide what was reached and how the plan ended. These are facts about
the past, never an instruction.

The levels are compared with the prices that were traded, in today's shares. The test compares
adjusted prices, where a dividend is no fall; for a level in dollars that the user can look up at a
broker, it is one.
"""

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from stock_scanner.config import Settings
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.plans import rule_texts
from stock_scanner.plans.plan import LevelId
from stock_scanner.plans.rules import (
    HAS_PLAN,
    HIGH,
    NO_PLAN_REASONS,
    day_values,
    exit_level,
    fixed_exit_settings,
    fixed_levels,
    no_plan_reasons,
    stop_candidates,
)
from stock_scanner.plans.simulation import (
    ExitReason,
    Exits,
    first_closes_below,
    fixed_exits,
    moving_exits,
)
from stock_scanner.plans.texts import EXIT_NAMES, LEVEL_NAMES
from stock_scanner.portfolio import texts
from stock_scanner.portfolio.money import cached_price
from stock_scanner.portfolio.snapshot import PurchaseSnapshot
from stock_scanner.portfolio.splits import AdjustedTransaction, Split, factor, later_splits
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.strategies import Strategy

_TRADED = ["open", "high", "low", "close"]


@dataclass(frozen=True)
class PlanStatus:
    """The plan of a purchase and what the price has done since. Prices are in today's shares.

    Attributes:
        strategy: The strategy that the user named.
        day: The session after whose close the plan is made, the last one before the purchase.
        paid: The price that was paid.
        problem: Why there is no plan, as a sentence. Then everything after it is empty.
        session: Which session since the purchase the newest price is of: 1 for that of the
            purchase, 0 if none is cached yet.
        until: The date of that price.
        stop: The stop-loss; None for the long-term plan.
        stop_reached_on: The first day whose low reached it.
        target: The sell level; None for the long-term plan.
        target_reached_on: The first day whose high reached it.
        max_sessions: The time limit; None for the long-term plan.
        time_limit_on: The day it passed.
        exit_level: The moving level of the long-term plan as of `until`; None for the others.
        closed_below_on: The first day that closed below the level of that day.
        level_closed_below: That level.
        ended_by: What ended the plan first by the rules of the test; None if nothing has.
        ended_on: When: the day of a sale, for the long-term plan the open after the close below.
    """

    strategy: Strategy
    day: date | None
    paid: float
    problem: str | None = None
    session: int = 0
    until: date | None = None
    stop: float | None = None
    stop_reached_on: date | None = None
    target: float | None = None
    target_reached_on: date | None = None
    max_sessions: int | None = None
    time_limit_on: date | None = None
    exit_level: float | None = None
    closed_below_on: date | None = None
    level_closed_below: float | None = None
    ended_by: ExitReason | None = None
    ended_on: date | None = None


@dataclass(frozen=True)
class LevelStatus:
    """The invalidation level stored at a purchase, in today's shares, and whether it held.

    Attributes:
        price: The level.
        name: What it was taken from.
        since: The first day whose close counts: not before the purchase, and after the scan
            that the level is from.
        closes: How many closes count so far.
        closed_below_on: The first day that closed below it; None if none did.
    """

    price: float
    name: str
    since: date
    closes: int
    closed_below_on: date | None


def plan_status(
    strategy: Strategy,
    purchase: AdjustedTransaction,
    bars: pd.DataFrame,
    until: date | None,
    settings: Settings,
) -> PlanStatus:
    """Return where the plan of a purchase stands.

    Args:
        strategy: The strategy that the user named.
        purchase: The purchase in today's shares.
        bars: All cached bars of the stock, as `PriceStore.load_bars` returns them.
        until: The last day that counts, that of the last sale; None if the position is open.
        settings: Application settings.
    """
    paid = float(purchase.price)
    bought = purchase.transaction.day
    entry = int(bars.index.searchsorted(pd.Timestamp(bought)))
    if entry == 0:
        return PlanStatus(strategy, None, paid, texts.no_price_before_text(bought))
    adjusted = adjusted_bars(bars)
    values = day_values(strategy, adjusted, settings)
    # In dollars as known on the day, as `make_plan` does it, but in today's shares.
    signal = values.iloc[[entry - 1]] * (
        bars["close"].iloc[entry - 1] / adjusted["close"].iloc[entry - 1]
    )
    day = bars.index[entry - 1].date()
    reason = no_plan_reasons(strategy, signal, settings.plans)[0]
    if reason != HAS_PLAN:
        text = rule_texts.no_plan_text(NO_PLAN_REASONS[reason], signal.iloc[0], settings)
        return PlanStatus(strategy, day, paid, text)

    end = len(bars) if until is None else int(bars.index.searchsorted(pd.Timestamp(until), "right"))
    since = _Since(bars.index[:end], entry)
    if strategy == Strategy.LONG_TERM:
        level = exit_level(values, settings.plans.long_term).to_numpy()[:end]
        return _moving(day, paid, bars, adjusted.iloc[:end], level, since)
    return _fixed(
        strategy, day, paid, signal, traded_prices(bars.iloc[:end], settings), since, settings
    )


def level_status(
    purchase: AdjustedTransaction,
    snapshot: PurchaseSnapshot,
    bars: pd.DataFrame,
    splits: tuple[Split, ...],
    until: date | None,
    settings: Settings,
) -> LevelStatus | None:
    """Return whether the price closed below the invalidation level stored at a purchase.

    Args:
        purchase: The purchase.
        snapshot: What was stored with it.
        bars: All cached bars of the stock.
        splits: All known splits of the stock.
        until: The last day that counts, that of the last sale; None if the position is open.
        settings: Application settings.

    Returns:
        None if no level was stored.
    """
    if snapshot.invalidation is None or snapshot.scan_date is None:
        return None
    # The level is in shares of the scan date, which can be another day than the purchase.
    price = snapshot.invalidation.price / float(factor(later_splits(splits, snapshot.scan_date)))
    traded = traded_prices(bars, settings)
    if until is not None:
        traded = traded.loc[: pd.Timestamp(until)]
    after_scan = int(traded.index.searchsorted(pd.Timestamp(snapshot.scan_date), side="right"))
    start = max(int(traded.index.searchsorted(pd.Timestamp(purchase.transaction.day))), after_scan)
    level = float(without_rounding_errors(np.array(price)))
    below = int(first_closes_below(traded, np.array([start]), level)[0])
    since = max(purchase.transaction.day, snapshot.scan_date)
    return LevelStatus(
        price=level,
        name=snapshot.invalidation.name,
        since=since,
        closes=max(len(traded) - start, 0),
        closed_below_on=traded.index[below].date() if below < len(traded) else None,
    )


def plan_sentences(status: PlanStatus, bought: date) -> list[str]:
    """Return where a plan stands in words.

    Args:
        status: The status.
        bought: The date of the purchase.
    """
    if status.problem is not None:
        return [status.problem]
    lines = [texts.session_text(status.session, status.max_sessions, status.time_limit_on)]
    if status.exit_level is not None:
        lines.append(texts.exit_level_text(status.exit_level, status.until, status.closed_below_on))
    for level, price, reached in (
        (LevelId.STOP, status.stop, status.stop_reached_on),
        (LevelId.TARGET, status.target, status.target_reached_on),
    ):
        if price is not None:
            lines.append(texts.reached_text(LEVEL_NAMES[level], price, reached, bought))
    if status.ended_by is not None and status.ended_on is not None:
        lines.append(texts.ended_text(status.ended_on, EXIT_NAMES[status.ended_by]))
    return lines


def level_sentence(status: LevelStatus) -> str:
    """Return whether the invalidation level of a purchase held, in words."""
    return texts.invalidation_status_text(
        status.price, status.name, status.closed_below_on, waiting=not status.closes
    )


def traded_prices(bars: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """Return the traded prices of cached bars in today's shares, without dividends taken out.

    They lose the digits that only come from the 32-bit numbers of the source: a high of 103.00
    would else not reach a level of 103.00.
    """
    digits = settings.portfolio.cached_price_digits
    return bars[_TRADED].map(lambda price: float(cached_price(price, digits)))


@dataclass(frozen=True)
class _Since:
    """The sessions that count, and the position of that of the purchase among them."""

    days: pd.DatetimeIndex
    entry: int

    @property
    def sessions(self) -> int:
        return max(len(self.days) - self.entry, 0)

    @property
    def until(self) -> date | None:
        return self.days[-1].date() if self.sessions else None

    def day_of(self, bar: int) -> date | None:
        return self.days[bar].date() if bar < len(self.days) else None


def _fixed(
    strategy: Strategy,
    day: date,
    paid: float,
    signal: pd.DataFrame,
    traded: pd.DataFrame,
    since: _Since,
    settings: Settings,
) -> PlanStatus:
    """Return the status of a plan with a stop-loss, a sell level and a time limit."""
    rules = fixed_exit_settings(strategy, settings.plans)
    assert rules is not None
    levels = fixed_levels(
        np.array([paid]),
        stop_candidates(strategy, signal, settings.plans),
        signal[HIGH].to_numpy(),
        rules,
    )
    stop, target = without_rounding_errors(levels.stop), without_rounding_errors(levels.target)
    never = np.array([np.inf])

    def ends(low: np.ndarray, high: np.ndarray, sessions: int) -> tuple[ExitReason, date | None]:
        """Return how a trade with some of the levels ends, and when."""
        if not since.sessions:
            return ExitReason.OPEN, None
        exits: Exits = fixed_exits(traded, np.array([since.entry]), low, high, sessions)
        reason = exits.reason_of(0)
        return reason, None if reason is ExitReason.OPEN else since.day_of(int(exits.bar[0]))

    def reached(low: np.ndarray, high: np.ndarray, wanted: ExitReason) -> date | None:
        """Return the day on which a level was reached, whatever else was."""
        reason, found = ends(low, high, since.sessions)
        return found if reason is wanted else None

    limit = rules.max_sessions
    ended_by, ended_on = ends(stop, target, limit)
    return PlanStatus(
        strategy=strategy,
        day=day,
        paid=paid,
        session=since.sessions,
        until=since.until,
        stop=float(stop[0]),
        stop_reached_on=reached(stop, never, ExitReason.STOP),
        target=float(target[0]),
        target_reached_on=reached(-never, target, ExitReason.TARGET),
        max_sessions=limit,
        time_limit_on=since.day_of(since.entry + limit - 1),
        ended_by=None if ended_by is ExitReason.OPEN else ended_by,
        ended_on=ended_on,
    )


def _moving(
    day: date,
    paid: float,
    bars: pd.DataFrame,
    adjusted: pd.DataFrame,
    level: np.ndarray,
    since: _Since,
) -> PlanStatus:
    """Return the status of the long-term plan. Closes and levels are both adjusted ones."""

    def in_dollars(bar: int) -> float:
        return float(level[bar] * bars["close"].iloc[bar] / adjusted["close"].iloc[bar])

    below, level_below, ended_by, ended_on = None, None, None, None
    if since.sessions:
        start = np.array([since.entry])
        first = int(first_closes_below(adjusted, start, level)[0])
        below = since.day_of(first)
        level_below = None if below is None else in_dollars(first)
        exits = moving_exits(adjusted, start, level)
        if exits.reason_of(0) is ExitReason.MOVING_EXIT:
            ended_by, ended_on = ExitReason.MOVING_EXIT, since.day_of(int(exits.bar[0]))
    return PlanStatus(
        strategy=Strategy.LONG_TERM,
        day=day,
        paid=paid,
        session=since.sessions,
        until=since.until,
        exit_level=in_dollars(len(adjusted) - 1),
        closed_below_on=below,
        level_closed_below=level_below,
        ended_by=ended_by,
        ended_on=ended_on,
    )
