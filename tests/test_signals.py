"""Every signal rule: true, each condition failing, and the stated boundaries."""

from collections.abc import Sequence

import numpy as np
import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals import rules
from stock_scanner.signals.definitions import SIGNALS, SignalGroup
from stock_scanner.signals.engine import compute_signals
from tests.helpers import bars_from_closes, price_path, tune


def is_active(signal: str, raw_bars: pd.DataFrame, settings: Settings) -> bool:
    """Return whether the signal is active on the last day."""
    return bool(compute_signals(adjusted_bars(raw_bars), settings).active[signal].iloc[-1])


def last_detail(name: str, raw_bars: pd.DataFrame, settings: Settings) -> object:
    return compute_signals(adjusted_bars(raw_bars), settings).details[name].iloc[-1]


def with_short_averages(settings: Settings) -> Settings:
    """Averages over 1, 2 and 4 sessions; the long one must rise from day to day."""
    short = tune(settings, "signals", sma_short=1, sma_medium=2, sma_long=4)
    return tune(short, "signals.trend", rising_sessions=1)


def rising(sessions: int) -> list[float]:
    return [100.0 + day for day in range(sessions)]


def test_registry_describes_every_signal() -> None:
    assert list(SIGNALS) == [
        *["T1", "T2", "T3", "T4"],
        *["B1", "B2", "B3"],
        *["P1", "P2"],
        *["M1", "M2", "M3"],
        *["V1", "V2"],
        "R1",
    ]
    assert {signal.group for signal in SIGNALS.values()} == set(SignalGroup)
    assert all(signal.name and signal.description.endswith(".") for signal in SIGNALS.values())


# T1


def test_t1_with_default_periods(settings: Settings) -> None:
    # The average of 200 sessions exists 20 sessions ago only with 220 bars.
    assert is_active("T1", bars_from_closes(rising(220)), settings)
    assert not is_active("T1", bars_from_closes(rising(219)), settings)
    # 370 is below the 50-session average of about 373.
    assert not is_active("T1", bars_from_closes([*rising(299), 370.0]), settings)


@pytest.mark.parametrize(
    ("closes", "expected"),
    [
        ([5, 1, 1, 5, 6], True),  # 6 > 5.5 > 3.25, up from 3
        ([6, 1, 1, 5, 6], False),  # long average unchanged at 3.25
        ([9, 1, 1, 5, 6], False),  # long average down from 4
        ([1, 10, 10, 4, 5], False),  # medium average 4.5 below the long one, 7.25
        ([1, 1, 5, 7, 6], False),  # close 6 below the medium average, 6.5
        ([1, 1, 5, 6, 6], False),  # close equal to the medium average
    ],
)
def test_t1_conditions(settings: Settings, closes: list[float], expected: bool) -> None:
    assert is_active("T1", bars_from_closes(closes), with_short_averages(settings)) == expected


# T2


@pytest.mark.parametrize(("days_up", "expected"), [(0, False), (1, True), (10, True), (11, False)])
def test_t2_cross_within_10_sessions(settings: Settings, days_up: int, expected: bool) -> None:
    # Both averages are 100 until the first higher close, which is the cross.
    closes = [100.0] * 250 + [101.0 + day for day in range(days_up)]
    assert is_active("T2", bars_from_closes(closes), settings) == expected


def test_t2_needs_the_average_to_be_still_above(settings: Settings) -> None:
    short = with_short_averages(settings)
    assert is_active("T2", bars_from_closes([5, 5, 5, 5, 9]), short)
    # Averages 7 and 6 on the day of the cross, 5 and 5 today.
    assert not is_active("T2", bars_from_closes([5, 5, 5, 5, 9, 1]), short)


# T3


@pytest.mark.parametrize(
    ("legs", "expected"),
    [
        ([(10, 6), (18, 6), (12, 6), (20, 6)], True),
        ([(12, 6), (18, 6), (10, 6), (20, 6)], False),  # lower low
        ([(10, 6), (18, 6), (10, 6), (20, 6)], False),  # equal lows
        ([(10, 6), (18, 6), (12, 6), (18, 6)], False),  # close equal to the swing high
        ([(10, 6), (18, 6), (12, 6), (20, 5)], True),  # confirmed today
        ([(10, 6), (18, 6), (12, 6), (20, 4)], False),  # second low not confirmed yet
    ],
)
def test_t3(settings: Settings, legs: list[tuple[float, int]], expected: bool) -> None:
    assert is_active("T3", bars_from_closes(price_path(20, *legs)), settings) == expected


def test_t3_shows_the_swings(settings: Settings) -> None:
    raw = bars_from_closes(price_path(20, (10, 6), (18, 6), (12, 6), (20, 6)))
    assert last_detail("swing_low", raw, settings) == 12
    assert last_detail("swing_high", raw, settings) == 18


# T4


def test_t4_with_default_periods(settings: Settings) -> None:
    # The 40-week average 4 weeks ago needs 40 + 3 completed weeks before this one.
    assert is_active("T4", bars_from_closes(rising(43 * 5 + 1)), settings)
    assert not is_active("T4", bars_from_closes(rising(43 * 5)), settings)
    assert not is_active("T4", bars_from_closes(rising(300)[::-1]), settings)


@pytest.mark.parametrize(
    ("two_weeks_ago", "last_week", "today", "expected"),
    [
        (10, 5, 11, True),  # average 8, up from 7.5
        (10, 5, 10, False),  # average unchanged at 7.5
        (10, 5, 7, False),  # close above the average of 6, but that is down from 7.5
        (1, 5, 4, False),  # average 4.5 is up from 3, but the close is below it
        (1, 5, 5, False),  # close equal to the average
    ],
)
def test_t4_conditions(
    settings: Settings, two_weeks_ago: float, last_week: float, today: float, expected: bool
) -> None:
    short = tune(settings, "signals.trend", weekly_average_weeks=2, weekly_rising_weeks=1)
    closes = [two_weeks_ago] * 5 + [last_week] * 5 + [today]
    assert is_active("T4", bars_from_closes(closes), short) == expected


# B1


@pytest.mark.parametrize(
    ("closes", "volume", "expected"),
    [
        ([100.0] * 50 + [101.0], 1500, True),  # exactly 1.5 times the average
        ([100.0] * 50 + [101.0], 1499, False),
        ([100.0] * 50 + [100.0], 1500, False),  # equal to the highest close
        ([100.0] * 49 + [101.0], 1500, False),  # one session short
        ([102.0] + [100.0] * 49 + [101.0], 1500, False),  # higher close 50 sessions ago
        ([102.0] + [100.0] * 50 + [101.0], 1500, True),  # 51 sessions ago
    ],
)
def test_b1(settings: Settings, closes: list[float], volume: float, expected: bool) -> None:
    raw = bars_from_closes(closes, volumes={-1: volume})
    assert is_active("B1", raw, settings) == expected
    level = last_detail("breakout_level", raw, settings)
    assert level == 100 if expected else np.isnan(level)


def test_b1_compares_closes_not_highs(settings: Settings) -> None:
    raw = bars_from_closes([100.0] * 50 + [101.0], highs={20: 150}, volumes={-1: 1500})
    assert is_active("B1", raw, settings)


def test_b1_needs_trading_before(settings: Settings) -> None:
    raw = bars_from_closes([100.0] * 50 + [101.0]).assign(volume=0.0)
    assert not is_active("B1", raw, settings)


# B2


@pytest.mark.parametrize(
    ("closes", "expected"),
    [
        ([100.0] * 252 + [101.0], True),
        ([100.0] * 252 + [100.0], False),
        ([100.0] * 251 + [101.0], False),  # one session short
        ([102.0] + [100.0] * 251 + [101.0], False),  # higher close 252 sessions ago
        ([102.0] + [100.0] * 252 + [101.0], True),  # 253 sessions ago
    ],
)
def test_b2(settings: Settings, closes: list[float], expected: bool) -> None:
    assert is_active("B2", bars_from_closes(closes), settings) == expected


# B3


def after_breakout(
    age: int = 5,
    touch: float = 101.0,
    touch_day: int = -2,
    close_on_touch_day: float = 105.0,
    last_close: float = 107.0,
) -> pd.DataFrame:
    """A breakout above 100 `age` sessions ago, then closes of 105 with highs of 106."""
    closes = [100.0] * 50 + [110.0] + [105.0] * (age - 1) + [last_close]
    if close_on_touch_day != 105.0:
        closes[touch_day] = close_on_touch_day
    highs = {-1 - back: 106.0 for back in range(1, age)}
    return bars_from_closes(closes, highs=highs, lows={touch_day: touch}, volumes={50: 2000})


@pytest.mark.parametrize(("age", "expected"), [(2, False), (3, True), (15, True), (16, False)])
def test_b3_age_of_the_breakout(settings: Settings, age: int, expected: bool) -> None:
    raw = after_breakout(age)
    assert is_active("B3", raw, settings) == expected
    level = last_detail("breakout_level", raw, settings)
    assert level == 100 if expected else np.isnan(level)


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"touch": 102.0}, True),  # exactly 2% above the level
        ({"touch": 102.1}, False),
        ({"touch": 90.0}, True),  # only closes may not fall below the level
        ({"close_on_touch_day": 98.0, "touch": 98.0}, True),  # exactly 2% below
        ({"close_on_touch_day": 97.5, "touch": 97.5}, False),
        ({"last_close": 106.0}, False),  # not above yesterday's high
        ({"touch_day": -1}, True),  # today's low counts
        ({"touch_day": -5}, True),  # the day after the breakout counts
        ({"touch_day": -6}, False),  # the day of the breakout does not
    ],
)
def test_b3_conditions(settings: Settings, changes: dict[str, float], expected: bool) -> None:
    assert is_active("B3", after_breakout(**changes), settings) == expected


@pytest.mark.parametrize(("touch", "expected"), [(112.0, True), (113.0, False)])
def test_b3_uses_the_most_recent_breakout(settings: Settings, touch: float, expected: bool) -> None:
    # Breakouts above 100 (then a touch of 101) and above 110.
    closes = [100.0] * 50 + [110.0, 105.0, 105.0, 120.0, 115.0, 115.0, 115.0, 116.0]
    raw = bars_from_closes(closes, lows={51: 101, -2: touch}, volumes={50: 2000, 53: 5000})
    assert is_active("B3", raw, settings) == expected
    if expected:
        assert last_detail("breakout_level", raw, settings) == 110


def test_b3_ignores_a_breakout_that_is_too_recent(settings: Settings) -> None:
    # A second breakout yesterday does not hide the one from 4 sessions ago.
    closes = [100.0] * 50 + [110.0, 105.0, 105.0, 111.0, 112.0]
    raw = bars_from_closes(closes, lows={51: 101}, volumes={50: 2000, 53: 5000})
    assert is_active("B1", raw.iloc[:-1], settings)
    assert is_active("B3", raw, settings)
    assert last_detail("breakout_level", raw, settings) == 100


def test_breakout_level_belongs_to_b1_if_b3_is_active_too(settings: Settings) -> None:
    closes = [100.0] * 50 + [110.0, 105.0, 105.0, 112.0]
    raw = bars_from_closes(closes, lows={51: 101}, volumes={50: 2000, 53: 5000})
    assert is_active("B1", raw, settings)
    assert is_active("B3", raw, settings)
    assert last_detail("breakout_level", raw, settings) == 110


# P1 and P2

PULLBACKS = [("P1", 50), ("P2", 20)]


def touching(average: int, days_ago: int, distance: float, sessions: int = 300) -> pd.DataFrame:
    """A steady uptrend whose low came to `distance` (a fraction) from its average."""
    closes = rising(sessions)
    end = sessions - days_ago
    mean = sum(closes[end - average : end]) / average
    return bars_from_closes(closes, lows={end - 1: mean * (1 + distance)})


@pytest.mark.parametrize(("signal", "average"), PULLBACKS)
@pytest.mark.parametrize(
    ("days_ago", "distance", "expected"),
    [
        (0, 0.0, True),
        (0, -0.0199, True),
        (0, 0.0199, True),
        (0, -0.025, False),
        (0, 0.025, False),
        (2, 0.0, True),  # the third of the last 3 sessions
        (3, 0.0, False),
    ],
)
def test_pullback_touch(
    settings: Settings, signal: str, average: int, days_ago: int, distance: float, expected: bool
) -> None:
    raw = touching(average, days_ago, distance)
    assert is_active(signal, raw, settings) == expected


@pytest.mark.parametrize(("signal", "average"), PULLBACKS)
def test_pullback_needs_t1_and_a_close_above_yesterdays_high(
    settings: Settings, signal: str, average: int
) -> None:
    raw = touching(average, 0, 0.0)
    below_high = raw.copy()
    below_high.iloc[-2, raw.columns.get_loc("high")] = raw["close"].iloc[-1]
    assert not is_active(signal, below_high, settings)
    # With 219 sessions T1 is not known yet.
    assert is_active(signal, touching(average, 0, 0.0, sessions=220), settings)
    assert not is_active(signal, touching(average, 0, 0.0, sessions=219), settings)


@pytest.mark.parametrize(("low", "expected"), [(98.0, True), (97.9, False), (102.0, True)])
def test_pullback_distance_of_exactly_2_percent(
    settings: Settings, low: float, expected: bool
) -> None:
    bars = adjusted_bars(bars_from_closes([103.0, 104.0], lows={-1: low}))
    always = pd.Series(True, index=bars.index)
    average = pd.Series(100.0, index=bars.index)
    result = rules.pullback(bars, always, average, settings.signals.pullback)
    assert result.iloc[-1] == expected
    assert not rules.pullback(bars, ~always, average, settings.signals.pullback).any()


# M1


@pytest.mark.parametrize(
    ("jump", "days_since", "expected"),
    [
        (10, 0, True),  # from 0 to 10 / (10 + 13) = 43
        (5, 0, False),  # to 5 / (5 + 13) = 28
        (10, 2, True),  # the third of the last 3 sessions
        (10, 3, False),
    ],
)
def test_m1(settings: Settings, jump: float, days_since: int, expected: bool) -> None:
    # Unchanged closes after the jump leave the RSI where it is.
    closes = price_path(100, (70, 30)) + [70.0 + jump] * (days_since + 1)
    assert is_active("M1", bars_from_closes(closes), settings) == expected


@pytest.mark.parametrize(
    ("rsi", "expected"),
    [([30, 31], True), ([29, 30], False), ([31, 32], False), ([np.nan, 31], False)],
)
def test_m1_boundary_at_30(settings: Settings, rsi: Sequence[float], expected: bool) -> None:
    result = rules.oversold_recovery(pd.Series(rsi), settings.signals.momentum)
    assert result.iloc[-1] == expected


# M2


def two_lows(second_low: float, days_after: int = 6) -> pd.DataFrame:
    """A steep fall to 70 (bar 26), a rally, and a slower fall to the second low (bar 44)."""
    path = price_path(100, (100, 20), (70, 6), (85, 6), (second_low, 12), (75, 6))
    return bars_from_closes(path + [75.0] * (days_after - 6))


@pytest.mark.parametrize(
    ("second_low", "days_after", "expected"),
    [
        (69, 6, True),
        (70, 6, False),  # equal, not lower
        (71, 6, False),
        (69, 41, True),  # today is bar 85: bar 26 is the oldest of the last 60
        (69, 42, False),
    ],
)
def test_m2(settings: Settings, second_low: float, days_after: int, expected: bool) -> None:
    assert is_active("M2", two_lows(second_low, days_after), settings) == expected


def test_m2_needs_a_higher_rsi(settings: Settings) -> None:
    # A gentle first decline and a crash to the second low: the RSI is lower as well.
    path = price_path(100, (110, 20), (100, 12), (104, 6), (60, 6), (70, 6))
    result = compute_signals(adjusted_bars(bars_from_closes(path)), settings)
    assert result.details["swing_low"].iloc[-1] == 60
    assert result.details["rsi"].iloc[44] < result.details["rsi"].iloc[32]
    assert not result.active["M2"].iloc[-1]


# M3


@pytest.mark.parametrize(("days_since", "expected"), [(0, True), (2, True), (3, False)])
def test_m3_cross_above_zero(settings: Settings, days_since: int, expected: bool) -> None:
    # Both lines are 0 until the first higher close.
    raw = bars_from_closes([100.0] * 40 + [101.0 + day for day in range(days_since + 1)])
    assert is_active("M3", raw, settings) == expected
    assert last_detail("m3_above_zero", raw, settings)


def test_m3_cross_below_zero(settings: Settings) -> None:
    raw = bars_from_closes([*price_path(100, (60, 40)), 70.0])
    assert is_active("M3", raw, settings)
    assert last_detail("macd", raw, settings) < 0
    assert not last_detail("m3_above_zero", raw, settings)


def test_m3_without_a_cross(settings: Settings) -> None:
    raw = bars_from_closes([100.0] * 40 + [99.0])
    assert not is_active("M3", raw, settings)
    assert last_detail("m3_above_zero", raw, settings) is pd.NA


@pytest.mark.parametrize(("flat", "expected"), [(33, False), (34, True)])
def test_m3_needs_both_lines_on_the_day_before(
    settings: Settings, flat: int, expected: bool
) -> None:
    raw = bars_from_closes([100.0] * flat + [101.0])
    assert is_active("M3", raw, settings) == expected


# V1


def test_v1_with_default_periods(settings: Settings) -> None:
    assert is_active("V1", bars_from_closes(rising(50)), settings)
    assert not is_active("V1", bars_from_closes(rising(49)), settings)
    assert not is_active("V1", bars_from_closes([*rising(50), 100.0]), settings)


@pytest.mark.parametrize(("flat_days", "expected"), [(47, False), (48, True)])
def test_v1_looks_back_50_sessions(settings: Settings, flat_days: int, expected: bool) -> None:
    # The total is 0, 1000, 100, stays at 100 and ends at 600.
    closes = [100.0, 101.0, *[100.0] * (flat_days + 1), 101.0]
    raw = bars_from_closes(closes, volumes={2: 900, -1: 500})
    assert is_active("V1", raw, settings) == expected


def test_v1_reaching_the_old_high_again_counts(settings: Settings) -> None:
    closes = [100.0] * 50 + [101.0, 100.0, 101.0]
    assert is_active("V1", bars_from_closes(closes), settings)


def test_v1_without_any_movement(settings: Settings) -> None:
    assert not is_active("V1", bars_from_closes([100.0] * 60), settings)


# V2


@pytest.mark.parametrize(
    ("up_volume", "sessions", "expected"),
    [
        (1200, 51, False),  # exactly 1.2
        (1201, 51, True),
        (1201, 50, False),  # the first day has no previous close
    ],
)
def test_v2_ratio(settings: Settings, up_volume: float, sessions: int, expected: bool) -> None:
    # Up and down days in turn, 25 of each in 50 sessions.
    closes = [100.0 + day % 2 for day in range(sessions)]
    volumes = {day: up_volume for day in range(1, sessions, 2)}
    assert is_active("V2", bars_from_closes(closes, volumes=volumes), settings) == expected


def test_v2_without_down_days(settings: Settings) -> None:
    assert is_active("V2", bars_from_closes(rising(51)), settings)
    assert not is_active("V2", bars_from_closes([100.0] * 51), settings)
