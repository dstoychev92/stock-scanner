"""Where the plan and the invalidation level of a purchase stand."""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from fractions import Fraction

import numpy as np
import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.invalidation import InvalidationSource
from stock_scanner.plans.simulation import ExitReason, simulate
from stock_scanner.portfolio import plan_status as module
from stock_scanner.portfolio.plan_status import (
    PlanStatus,
    level_sentence,
    level_status,
    plan_sentences,
    plan_status,
)
from stock_scanner.portfolio.snapshot import PurchaseSnapshot, ShownLevel, SnapshotState
from stock_scanner.portfolio.splits import (
    AdjustedTransaction,
    Split,
    adjust_for_splits,
    bars_in_own_shares,
    splits_in,
)
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.strategies import Strategy
from tests.plan_helpers import QUIET, Bar, ohlc, signal_on
from tests.portfolio_helpers import BUY, typed

SHORT, MEDIUM, LONG = Strategy
BOUGHT = 30  # position of the bar of the purchase


def raw(bars: Sequence[Bar]) -> pd.DataFrame:
    """Bars as the cache returns them, without dividends and splits."""
    frame = ohlc(bars).drop(columns=["raw_close", "traded_value"])
    return frame.assign(adj_close=frame["close"], dividend=0.0, split_ratio=0.0)


def after_quiet(*bars: Bar) -> pd.DataFrame:
    """Quiet bars, then the purchase on bar `BOUGHT`, then the given ones after it."""
    return raw([QUIET] * (BOUGHT + 1) + list(bars))


def day(position: int) -> date:
    return pd.bdate_range("2020-01-06", periods=400)[position].date()


def bought(
    price: str = "100", on: date | None = None, splits: Sequence[Split] = ()
) -> AdjustedTransaction:
    return adjust_for_splits(typed(1, BUY, str(on or day(BOUGHT)), "10", price), splits)


def status(
    bars: pd.DataFrame, settings: Settings, strategy: Strategy = SHORT, **purchase: object
) -> PlanStatus:
    return plan_status(strategy, bought(**purchase), bars, None, settings)


def test_nothing_reached_yet(settings: Settings) -> None:
    found = status(after_quiet(QUIET, QUIET), settings)
    # The stop is the smallest risk below 100, the sell level twice the risk above.
    assert (found.stop, found.target, found.day) == (98.5, 103.0, day(BOUGHT - 1))
    assert (found.session, found.until, found.max_sessions) == (3, day(32), 10)
    assert [found.stop_reached_on, found.target_reached_on, found.time_limit_on] == [None] * 3
    assert (found.ended_by, found.ended_on) == (None, None)
    assert plan_sentences(found, day(BOUGHT)) == [
        "Session 3 of 10: the time limit has not passed.",
        "Stop-loss 98.50: not reached.",
        "Sell level 103.00: not reached.",
    ]


def test_the_stop_is_reached_by_a_low(settings: Settings) -> None:
    found = status(after_quiet(QUIET, (100, 101, 98.5, 100)), settings)
    assert (found.stop_reached_on, found.target_reached_on) == (day(32), None)
    assert (found.ended_by, found.ended_on) == (ExitReason.STOP, day(32))


def test_the_sell_level_is_reached_by_a_high(settings: Settings) -> None:
    # The source sends 103 as a 32-bit number that can be a little lower.
    found = status(after_quiet((100, 102.99999237, 99, 100)), settings)
    assert (found.target_reached_on, found.stop_reached_on) == (day(31), None)
    assert (found.ended_by, found.ended_on) == (ExitReason.TARGET, day(31))


def test_each_level_is_a_fact_of_its_own(settings: Settings) -> None:
    found = status(after_quiet((100, 104, 99, 100), QUIET, (100, 101, 90, 95)), settings)
    assert (found.target_reached_on, found.stop_reached_on) == (day(31), day(33))
    # The plan ended with the first of them.
    assert (found.ended_by, found.ended_on) == (ExitReason.TARGET, day(31))
    assert plan_sentences(found, day(BOUGHT))[-1] == (
        f"By the rules of its test, the plan ended on {day(31)}, at the sell level."
    )


def test_both_levels_in_one_session(settings: Settings) -> None:
    found = status(after_quiet((100, 104, 98, 100)), settings)
    assert found.target_reached_on == found.stop_reached_on == day(31)
    assert found.ended_by is ExitReason.STOP


def test_the_time_limit(settings: Settings) -> None:
    # The day of the purchase is session 1, so nine later ones make ten.
    assert status(after_quiet(*[QUIET] * 8), settings).time_limit_on is None
    found = status(after_quiet(*[QUIET] * 11), settings)
    assert (found.session, found.time_limit_on) == (12, day(39))
    assert (found.ended_by, found.ended_on) == (ExitReason.TIME_LIMIT, day(39))
    assert plan_sentences(found, day(BOUGHT))[0] == (
        f"Session 12: the time limit of 10 sessions passed on {day(39)}."
    )


def test_the_day_of_the_purchase_counts_with_a_warning(settings: Settings) -> None:
    bars = raw([QUIET] * BOUGHT + [(100, 101, 95, 100)])
    found = status(bars, settings)
    assert found.stop_reached_on == day(BOUGHT)
    assert "Daily prices do not say" in plan_sentences(found, day(BOUGHT))[1]


def test_the_levels_come_from_the_price_paid(settings: Settings) -> None:
    found = status(after_quiet(QUIET), settings, price="101")
    # 98.50 is 2.5% below 101: far enough. The sell level is twice 2.50 above.
    assert (found.stop, found.target) == (98.5, 106.0)


def test_a_purchase_whose_day_is_not_cached_yet(settings: Settings) -> None:
    bars = raw([QUIET] * BOUGHT)
    found = status(bars, settings)
    assert (found.session, found.until, found.stop) == (0, None, 98.5)
    assert plan_sentences(found, day(BOUGHT))[0] == "No price since the purchase is cached yet."


def test_a_purchase_on_a_weekend(settings: Settings) -> None:
    friday = next(position for position in range(29, 40) if day(position).weekday() == 4)
    saturday = date.fromordinal(day(friday).toordinal() + 1)
    found = status(after_quiet(*[QUIET] * 12), settings, on=saturday)
    # The plan is that after the close of Friday, and Monday is the first session.
    assert found.day == day(friday)
    assert found.session == BOUGHT + 13 - (friday + 1)


def test_no_plan_and_why(settings: Settings) -> None:
    first = status(after_quiet(), settings, on=day(0))
    assert "no price from before" in first.problem
    assert plan_sentences(first, day(0)) == [first.problem]
    short = status(after_quiet(), settings, strategy=LONG)
    assert "history is too short" in short.problem
    assert short.stop is None


def test_a_closed_position_stops_the_clock(settings: Settings) -> None:
    bars = after_quiet(QUIET, QUIET, (100, 101, 90, 95))
    found = plan_status(SHORT, bought(), bars, day(32), settings)
    assert (found.session, found.until, found.stop_reached_on) == (3, day(32), None)


def rising(count: int, *last: float) -> pd.DataFrame:
    closes = [100 + 0.1 * number for number in range(count)] + list(last)
    return raw([(close, close + 0.5, close - 0.5, close) for close in closes])


def test_the_moving_exit_of_the_long_term_plan(settings: Settings) -> None:
    bars = rising(250)
    entry = day(240)
    found = plan_status(LONG, bought("124", entry), bars, None, settings)
    average = bars["close"].iloc[-200:].mean()
    assert found.exit_level == pytest.approx(0.97 * average)
    assert (found.closed_below_on, found.max_sessions, found.stop) == (None, None, None)

    fallen = rising(250, 90.0, 91.0)
    found = plan_status(LONG, bought("124", entry), fallen, None, settings)
    assert found.closed_below_on == day(250)
    # Sold at the next open, as in the test of the plan.
    assert (found.ended_by, found.ended_on) == (ExitReason.MOVING_EXIT, day(251))
    # A close below it before the next session is there: the plan has not ended yet.
    found = plan_status(LONG, bought("124", entry), fallen.iloc[:-1], None, settings)
    assert (found.closed_below_on, found.ended_by) == (day(250), None)


def test_a_split_after_the_purchase(settings: Settings) -> None:
    bars = after_quiet(QUIET, QUIET)
    bars.loc[pd.Timestamp(day(32)), "split_ratio"] = 4.0
    # The cache is in new shares: 400 was paid for an old one.
    found = status(bars, settings, price="400", splits=splits_in(bars, settings.portfolio, {}))
    assert (found.paid, found.stop, found.target) == (100, 98.5, 103)


def test_a_split_that_is_not_applied(settings: Settings) -> None:
    """The levels are in the dollars that were paid, on both sides of a spin-off."""
    # Before it 100 was traded. The source shows 80 there, a quarter more shares for each old one.
    bars = after_quiet(QUIET, QUIET, (81, 82, 79, 80))
    spin_off = pd.Timestamp(day(33))
    before = bars.index < spin_off
    bars.loc[before, ["open", "high", "low", "close", "adj_close"]] /= 1.251
    bars.loc[spin_off, "split_ratio"] = 1.251
    splits = splits_in(bars, settings.portfolio, {})
    assert [split.is_applied for split in splits] == [False]
    own = bars_in_own_shares(bars, splits)
    assert own["close"].iloc[[BOUGHT, -1]].tolist() == pytest.approx([100, 80])
    found = status(own, settings, splits=splits)
    # The price fell with the spin-off, as it does with a dividend.
    assert (found.paid, found.stop, found.target) == (100, 98.5, 103)
    assert found.stop_reached_on == day(33)
    held = level_status(bought(splits=splits), snapshot(day(29)), own, splits, None, settings)
    assert (held.price, held.closed_below_on) == (98, day(33))

    applied = splits_in(bars, settings.portfolio, {day(33): True})
    assert bars_in_own_shares(bars, applied) is bars
    found = status(bars, settings, splits=applied)
    assert found.paid == pytest.approx(100 / 1.251)
    assert found.stop_reached_on is None
    held = level_status(bought(splits=applied), snapshot(day(29)), bars, applied, None, settings)
    assert held.price == pytest.approx(98 / 1.251, abs=1e-4)
    assert held.closed_below_on is None


def test_a_dividend_is_no_adjustment_of_the_levels(settings: Settings) -> None:
    bars = after_quiet(QUIET, QUIET)
    bars.loc[: pd.Timestamp(day(31)), "adj_close"] = 90.0
    # Adjusted, the prices before the dividend are 10% lower. In dollars nothing changed.
    found = status(bars, settings)
    assert (found.stop, found.target, found.stop_reached_on) == (98.5, 103, None)


@pytest.mark.parametrize("strategy", [SHORT, MEDIUM, LONG])
def test_it_agrees_with_the_simulation(strategy: Strategy, settings: Settings) -> None:
    """A purchase at the open after a signal ends as the trade of the test does."""
    steps = np.random.default_rng(5).normal(0.0005, 0.012, 420)
    closes = np.round(100 * np.cumprod(1 + steps), 2)
    opens = np.append(100.0, closes[:-1])
    bars = raw(
        [
            (o, round(max(o, c) + 0.4, 2), round(min(o, c) - 0.4, 2), c)
            for o, c in zip(opens, closes, strict=True)
        ]
    )
    adjusted = adjusted_bars(bars)
    checked = 0
    for signal in range(210, 400, 3):
        trades = simulate(
            strategy, {"AAA": adjusted}, {"all": signal_on(adjusted, signal)}, settings
        )["all"].trades
        if trades.empty:
            continue
        trade = trades.iloc[0]
        entry = trade["entry_day"].date()
        purchase = adjust_for_splits(typed(1, BUY, str(entry), "1", str(trade["entry"])), ())
        found = plan_status(strategy, purchase, bars, None, settings)
        reason = found.ended_by or ExitReason.OPEN
        assert reason == trade["reason"]
        if reason is not ExitReason.OPEN:
            assert found.ended_on == trade["exit_day"].date()
        if strategy is not LONG:
            assert (found.stop, found.target) == pytest.approx((trade["stop"], trade["target"]))
        checked += 1
    assert checked > 10


def test_it_uses_the_functions_of_the_plans() -> None:
    rules = ("day_values", "stop_candidates", "fixed_levels", "exit_level", "no_plan_reasons")
    ends = ("fixed_exits", "moving_exits", "first_closes_below")
    assert {getattr(module, name).__module__ for name in rules} == {"stock_scanner.plans.rules"}
    assert {getattr(module, name).__module__ for name in ends} == {"stock_scanner.plans.simulation"}


# The invalidation level


def snapshot(scan_day: date, price: float = 98.0) -> PurchaseSnapshot:
    return PurchaseSnapshot(
        version=1,
        taken_at=datetime(2020, 3, 1, tzinfo=UTC),
        state=SnapshotState.RATED,
        scan_date=scan_day,
        invalidation=ShownLevel(
            price=price, source=InvalidationSource.LOW_SINCE_SWING_LOW, name="Low"
        ),
    )


def test_only_a_close_below_the_level_counts(settings: Settings) -> None:
    before = snapshot(day(BOUGHT - 1))
    # A low below it is no close, and a close at the level is not below it.
    bars = after_quiet((100, 101, 90, 98), (100, 101, 95, 97.99), (97, 98, 95, 96))
    found = level_status(bought(), before, bars, (), None, settings)
    assert (found.price, found.closed_below_on, found.closes) == (98, day(32), 4)
    assert level_sentence(found).endswith(f"closed below it first on {day(32)}.")
    held = level_status(bought(), before, bars, (), day(31), settings)
    assert held.closed_below_on is None
    assert level_sentence(held).endswith("no close has been below it.")


def test_no_close_from_before_the_level_counts(settings: Settings) -> None:
    # Recorded on bar 33 for a purchase on bar 30: the level is that of the later day.
    bars = after_quiet((97, 98, 90, 91), QUIET, QUIET)
    found = level_status(bought(), snapshot(day(33)), bars, (), None, settings)
    assert (found.closed_below_on, found.closes, found.since) == (None, 0, day(33))
    assert level_sentence(found).endswith("no later close is cached yet.")


def test_a_split_after_the_scan_moves_the_level(settings: Settings) -> None:
    split = Split(day(31), Fraction(4), is_plain=True)
    bars = after_quiet(QUIET, QUIET)
    found = level_status(
        bought(splits=[split]), snapshot(day(29), 392.0), bars, (split,), None, settings
    )
    assert found.price == 98
    later = level_status(
        bought(splits=[split]), snapshot(day(31), 98.0), bars, (split,), None, settings
    )
    assert later.price == 98


def test_no_level_was_stored(settings: Settings) -> None:
    empty = PurchaseSnapshot(
        version=1, taken_at=datetime(2020, 3, 1, tzinfo=UTC), state=SnapshotState.NO_SCAN
    )
    assert level_status(bought(), empty, after_quiet(), (), None, settings) is None
