"""The levels of the plans against hand calculations, and no look-ahead."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.plans.plan import make_plan, make_plans
from stock_scanner.plans.rules import (
    NO_CANDIDATE,
    NoPlanReason,
    StopAdjustment,
    day_values,
    fixed_levels,
)
from stock_scanner.plans.texts import PLAN_NOTES, plan_lines
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.strategies import Strategy
from tests.plan_helpers import QUIET, Bar, ohlc
from tests.test_universe_signals import random_bars

SHORT, MEDIUM, LONG = Strategy


def test_short_term_plan_by_hand(settings: Settings) -> None:
    # The low of 98 is five sessions old, the last that counts. True range 3 instead of 2 on that
    # day, then four quiet days: 2 + (3 - 2) / 14 x (13 / 14)^4 = 2.0531.
    bars = ohlc([*[QUIET] * 20, (100, 101, 98, 100), *[QUIET] * 4])
    plan = make_plan(SHORT, bars, settings)
    average_range = 2 + (13 / 14) ** 4 / 14
    stop = 98 - 0.25 * average_range
    assert plan.day == bars.index[-1].date()
    assert plan.reference_price == 100
    assert plan.buy_limit.price == pytest.approx(102)
    assert plan.stop.price == pytest.approx(stop)
    assert plan.stop_adjustment is None
    assert plan.target.price == pytest.approx(100 + 2 * (100 - stop))
    assert not plan.target_at_high
    assert plan.risk == pytest.approx((100 - stop) / 100)
    assert plan.reward == pytest.approx(2 * plan.risk)
    assert plan.reward_to_risk == pytest.approx(2)
    assert plan.max_sessions == 10
    assert plan.exit_level is None
    assert plan.stop.rule == (
        "The lowest low of the last 5 sessions, 98.00, less 0.25 times the average daily range of "
        "14 sessions, 2.05."
    )
    # One session later the low no longer counts.
    later = make_plan(SHORT, ohlc([*[QUIET] * 20, (100, 101, 98, 100), *[QUIET] * 5]), settings)
    assert later.stop.price == pytest.approx(99 - 0.25 * (2 + (13 / 14) ** 5 / 14))


def test_short_term_stop_is_kept_within_the_risk_bounds(settings: Settings) -> None:
    calm = make_plan(SHORT, ohlc([(100, 100.4, 99.6, 100)] * 20), settings)
    # 99.60 - 0.25 x 0.80 = 99.40 is only 0.6% below the close.
    assert calm.stop.price == pytest.approx(98.5)
    assert calm.stop_adjustment == StopAdjustment.MIN_RISK
    assert "closer than the smallest risk allowed. So it is 1.5% below" in calm.stop.rule
    wild = make_plan(SHORT, ohlc([(100, 110, 90, 100)] * 20), settings)
    assert wild.stop.price == pytest.approx(92)
    assert wild.stop_adjustment == StopAdjustment.MAX_RISK
    assert "further away than the largest risk allowed. So it is 8% below" in wild.stop.rule


@pytest.mark.parametrize(
    ("swing_high", "target", "at_high"),
    # The risk is 1.5 (1.5% of 100), so twice the risk is 103 and once is 101.50.
    [(102, 102, True), (101.5, 101.5, True), (101.4, 103, False), (103, 103, False)],
)
def test_short_term_target_at_the_swing_high(
    settings: Settings, swing_high: float, target: float, at_high: bool
) -> None:
    calm: Bar = (100, 100.4, 99.6, 100)
    bars = ohlc([*[calm] * 20, (100, swing_high, 99.6, 100), *[calm] * 5])
    plan = make_plan(SHORT, bars, settings)
    assert plan.stop.price == pytest.approx(98.5)
    assert plan.target.price == pytest.approx(target)
    assert plan.target_at_high == at_high
    assert ("The last swing high, because it comes before 2 times" in plan.target.rule) == at_high
    # One session earlier the swing high is not confirmed yet.
    assert not make_plan(SHORT, bars.iloc[:-1], settings).target_at_high


def flat(close: float, count: int, spread: float = 1) -> list[Bar]:
    return [(close, close + spread, close - spread, close)] * count


def test_medium_term_plan_takes_the_highest_support(settings: Settings) -> None:
    # A swing low at 90, then the price goes sideways at 100: the average is 100 but for the day
    # of the low, whose close is 95.
    bars = ohlc([*flat(100, 55), (95, 96, 90, 95), *flat(100, 20)])
    plan = make_plan(MEDIUM, bars, settings)
    # The average is (49 x 100 + 95) / 50 = 99.90 and 2% below it, 97.902, is too close (3%).
    # 1% below the low is 89.10, a risk of 10.9%.
    assert plan.stop.price == pytest.approx(89.1)
    assert plan.stop_adjustment is None
    assert plan.stop.rule == "1% below the lowest low since the last swing low, 90.00."
    assert plan.target.price == pytest.approx(100 + 3 * 10.9)
    assert plan.buy_limit.price == pytest.approx(103)
    assert plan.max_sessions == 60

    # The same at a last close of 104: now the average is far enough below and higher.
    higher = make_plan(
        MEDIUM, ohlc([*flat(100, 55), (95, 96, 90, 95), *flat(100, 19), *flat(104, 1)]), settings
    )
    average = (48 * 100 + 95 + 104) / 50
    assert higher.stop.price == pytest.approx(0.98 * average)
    assert higher.stop.rule == "2% below the 50-day average, 99.98."


def test_medium_term_stop_is_kept_within_the_risk_bounds(settings: Settings) -> None:
    # No swing low at all, and the average is too close.
    close = make_plan(MEDIUM, ohlc(flat(100, 60)), settings)
    assert close.stop.price == pytest.approx(97)
    assert close.stop_adjustment == StopAdjustment.MIN_RISK
    assert close.stop.rule == (
        "3% below the last close, 100.00: neither the 50-day average, 100.00, nor any swing "
        "low is far enough below it."
    )
    # The low of 80 is 20% below the price.
    far = make_plan(MEDIUM, ohlc([*flat(100, 55), (95, 96, 80, 95), *flat(100, 20)]), settings)
    assert far.stop.price == pytest.approx(88)
    assert far.stop_adjustment == StopAdjustment.MAX_RISK
    assert "So it is 12% below the last close, 100.00." in far.stop.rule


@pytest.mark.parametrize(
    ("year_high", "target", "at_high"),
    # The risk is 3, so three times the risk is 109 and one and a half times is 104.50.
    [(106, 106, True), (104.5, 104.5, True), (104, 109, False), (110, 109, False)],
)
def test_medium_term_target_at_the_high_of_the_year(
    settings: Settings, year_high: float, target: float, at_high: bool
) -> None:
    bars = ohlc([(100, year_high, 99, year_high), *flat(100, 251)])
    plan = make_plan(MEDIUM, bars, settings)
    assert plan.stop.price == pytest.approx(97)
    assert plan.target.price == pytest.approx(target)
    assert plan.target_at_high == at_high
    # After 252 sessions the high is out of the window.
    later = ohlc([(100, year_high, 99, year_high), *flat(100, 252)])
    assert not make_plan(MEDIUM, later, settings).target_at_high


def test_long_term_plan_by_hand(settings: Settings) -> None:
    plan = make_plan(LONG, ohlc([*flat(100, 199), *flat(110, 1)]), settings)
    average = (199 * 100 + 110) / 200
    assert plan.no_plan is None
    assert plan.exit_level.price == pytest.approx(0.97 * average)
    assert plan.risk == pytest.approx(1 - 0.97 * average / 110)
    assert plan.buy_limit.price == pytest.approx(113.3)
    assert plan.stop is plan.target is plan.max_sessions is plan.reward is None
    assert "a gap can cost more than the risk shown" in plan.exit_level.rule


@pytest.mark.parametrize(
    ("last_close", "reason", "text"),
    [
        (99, NoPlanReason.BELOW_LONG_AVERAGE, "is below the 200-day average, 100.00"),
        (99.999, NoPlanReason.BELOW_LONG_AVERAGE, "is less than a cent below the 200-day"),
        (100, None, None),
        # The average rises to 100.125 and 25% above it is 125.16.
        (125, None, None),
        (126, NoPlanReason.TOO_STRETCHED, "too far above its long-term average; wait"),
    ],
)
def test_long_term_plan_only_near_and_above_the_average(
    settings: Settings, last_close: float, reason: NoPlanReason | None, text: str | None
) -> None:
    plan = make_plan(LONG, ohlc([*flat(100, 199), *flat(last_close, 1)]), settings)
    assert plan.no_plan == reason
    if reason is not None:
        assert text in plan.no_plan_text
        assert plan.buy_limit is None
        assert plan.risk is None


def test_no_plan_with_a_short_history(settings: Settings) -> None:
    for strategy, enough in ((SHORT, 15), (MEDIUM, 50), (LONG, 200)):
        short = make_plan(strategy, ohlc(flat(100, enough - 1)), settings)
        assert short.no_plan == NoPlanReason.SHORT_HISTORY
        assert make_plan(strategy, ohlc(flat(100, enough)), settings).no_plan is None


def test_levels_of_many_entries_at_once(settings: Settings) -> None:
    levels = fixed_levels(
        entry=np.array([100.0, 100.0, 90.0]),
        candidates=np.array([[96.0, 90.0], [98.0, np.nan], [96.0, 80.0]]),
        high=np.array([107.0, np.nan, 200.0]),
        rules=settings.plans.medium_term,
    )
    # The third entry is below its first candidate: the other one counts.
    assert levels.stop == pytest.approx([96, 97, 80])
    assert levels.target == pytest.approx([107, 109, 120])
    assert levels.candidate.tolist() == [0, NO_CANDIDATE, 1]
    assert levels.at_high.tolist() == [True, False, False]


def test_plan_is_in_dollars_as_traded_on_the_day(settings: Settings) -> None:
    raw = random_bars(1)
    day = raw.index[600]
    before = make_plans(adjusted_bars(raw), settings, day.date())
    # Afterwards the stock is split 4 for 1 and pays a dividend: the cache holds other prices.
    split = raw.copy()
    split[["open", "high", "low", "close", "adj_close"]] /= 4
    split.loc[split.index[650], "split_ratio"] = 4.0
    split.loc[split.index[:650], "adj_close"] *= 0.99
    after = make_plans(adjusted_bars(split), settings, day.date())
    for strategy in Strategy:
        assert before[strategy].reference_price == pytest.approx(raw["close"].iloc[600])
        assert_same(before[strategy], after[strategy])


def test_no_look_ahead(settings: Settings) -> None:
    seen: set[object] = set()
    for seed in range(4):
        bars = adjusted_bars(random_bars(seed))
        full = {strategy: day_values(strategy, bars, settings) for strategy in Strategy}
        for end in range(1, len(bars) + 1, 9):
            past = bars.iloc[:end]
            for strategy in Strategy:
                pd.testing.assert_frame_equal(
                    day_values(strategy, past, settings).iloc[-1:],
                    full[strategy].iloc[end - 1 : end],
                    check_freq=False,
                    rtol=1e-12,
                )
        for end in range(200, len(bars), 50):
            changed = bars.copy()
            changed.iloc[end:] *= 3
            day = bars.index[end - 1].date()
            for strategy in Strategy:
                plan = make_plan(strategy, bars, settings, day)
                assert_same(plan, make_plan(strategy, bars.iloc[:end], settings))
                assert_same(plan, make_plan(strategy, changed, settings, day))
                seen |= {plan.no_plan, plan.stop_adjustment, (strategy, plan.target_at_high)}
    assert {NoPlanReason.BELOW_LONG_AVERAGE, *StopAdjustment} <= seen
    assert {(SHORT, True), (SHORT, False), (MEDIUM, True), (MEDIUM, False)} <= seen


def assert_same(first: object, second: object) -> None:
    """Compare two plans; the numbers may differ by rounding errors, the texts may not."""
    one, two = vars(first), vars(second)
    for name, value in one.items():
        if hasattr(value, "price"):
            assert value.price == pytest.approx(two[name].price, rel=1e-9)
            assert value.rule == two[name].rule
        elif isinstance(value, float):
            assert value == pytest.approx(two[name], rel=1e-9)
        else:
            assert value == two[name]


def test_plan_of_an_unknown_day(settings: Settings) -> None:
    with pytest.raises(KeyError):
        make_plan(SHORT, ohlc(flat(100, 20)), settings, date(1999, 1, 1))


def test_plan_as_text(settings: Settings) -> None:
    lines = plan_lines(make_plan(SHORT, ohlc(flat(100, 20)), settings))
    assert lines == [
        "Short-term plan after the close of 2020-01-31, 100.00",
        "Buy limit: 102.00 (+2.0%). Buy at up to this price in the next session: 2% above the "
        "last close, 100.00. If the stock opens higher, do not buy.",
        "Stop-loss: 98.50 (-1.5%). The lowest low of the last 5 sessions, 99.00, less 0.25 times "
        "the average daily range of 14 sessions, 2.00.",
        "Sell level: 103.00 (+3.0%). 2 times the risk of 1.50 above the last close.",
        "Time limit: 10 sessions. If neither level is reached, sell at the close of session 10, "
        "the day of buying counted as the first.",
        "Risk: 1.5%",
        "Reward: 3.0%, 2.0 times the risk",
        *PLAN_NOTES,
    ]
    none = plan_lines(make_plan(LONG, ohlc(flat(100, 20)), settings))
    assert none[1] == "No plan: the price history is too short for its levels."
