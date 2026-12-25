import numpy as np
import pandas as pd
import pytest

from stock_scanner import indicators

NAN = float("nan")


def series(*values: float) -> pd.Series:
    return pd.Series(values, index=pd.bdate_range("2024-01-01", periods=len(values)), dtype=float)


def assert_values(actual: pd.Series, *expected: float) -> None:
    assert actual.to_list() == pytest.approx(list(expected), nan_ok=True)


def test_simple_moving_average_is_nan_until_the_window_is_full() -> None:
    assert_values(indicators.simple_moving_average(series(1, 2, 6, 7), 3), NAN, NAN, 3, 5)


def test_crossed_above_needs_a_day_at_or_below_before() -> None:
    line = series(NAN, 5, 4, 5, 6, 3, 7)
    assert indicators.crossed_above(line, 4.0).to_list() == [
        False,
        False,  # nothing is known about the day before
        False,
        True,  # from exactly at the level
        False,
        False,
        True,
    ]


def test_occurred_within_counts_today_as_the_first_session() -> None:
    events = pd.Series([True, False, False, False])
    assert indicators.occurred_within(events, 3).to_list() == [True, True, True, False]


def test_rsi_first_value_and_wilder_step() -> None:
    # Changes +1, -1, +4: first averages over 3 days are gain 5/3 and loss 1/3.
    # Then +0, -2: gain (5/3 x 2 + 0) / 3 = 10/9 and loss (1/3 x 2 + 2) / 3 = 8/9.
    rsi = indicators.relative_strength_index(series(10, 11, 10, 14, 12), 3)
    assert_values(rsi, NAN, NAN, NAN, 100 * 5 / 6, 100 * 10 / 18)


def test_rsi_extremes() -> None:
    assert indicators.relative_strength_index(series(1, 2, 3, 4), 3).iloc[-1] == 100
    assert indicators.relative_strength_index(series(4, 3, 2, 1), 3).iloc[-1] == 0
    assert indicators.relative_strength_index(series(4, 4, 4, 4), 3).iloc[-1] == 50
    assert indicators.relative_strength_index(series(4), 3).isna().all()


def test_macd_equals_the_explicit_recursion() -> None:
    close = series(10, 12, 11, 15, 14, 18, 17)
    fast, slow, signal = 2, 4, 3

    def average(values: list[float], sessions: int) -> list[float]:
        weight = 2 / (sessions + 1)
        result = [values[0]]
        for value in values[1:]:
            result.append(weight * value + (1 - weight) * result[-1])
        return result

    prices = close.to_list()
    pairs = zip(average(prices, fast), average(prices, slow), strict=True)
    line = [quick - lazy for quick, lazy in pairs]
    signal_line = average(line, signal)
    result = indicators.macd(close, fast, slow, signal)
    assert_values(result["line"], NAN, NAN, NAN, *line[3:])
    assert_values(result["signal"], NAN, NAN, NAN, NAN, NAN, *signal_line[5:])
    assert result["histogram"].iloc[-1] == pytest.approx(line[-1] - signal_line[-1])


def test_on_balance_volume_up_down_and_unchanged() -> None:
    obv = indicators.on_balance_volume(series(10, 11, 9, 9, 10), series(500, 100, 30, 70, NAN))
    assert_values(obv, 0, 100, 70, 70, 70)


def test_up_down_volume_leaves_out_unchanged_days() -> None:
    totals = indicators.up_down_volume(series(10, 11, 9, 9), series(500, 100, 30, 70), 3)
    assert_values(totals["up"], NAN, NAN, NAN, 100)
    assert_values(totals["down"], NAN, NAN, NAN, 30)


def test_swing_low_is_known_only_after_its_confirmation() -> None:
    swings = indicators.confirmed_swing_lows(series(5, 4, 3, 4, 5, 6), side_bars=2)
    # The low of 3 is bar 2; two more bars confirm it on bar 4.
    assert_values(swings["price"], NAN, NAN, NAN, NAN, 3, 3)
    assert_values(swings["position"], NAN, NAN, NAN, NAN, 2, 2)
    assert swings["previous_price"].isna().all()


def test_previous_swing_low_and_high() -> None:
    values = series(5, 3, 5, 4, 6)
    lows = indicators.confirmed_swing_lows(values, side_bars=1)
    assert lows.iloc[-1].to_list() == [4, 3, 3, 1]
    highs = indicators.confirmed_swing_highs(-values, side_bars=1)
    assert highs.iloc[-1].to_list() == [-4, 3, -3, 1]


def test_first_of_equal_lows_counts() -> None:
    swings = indicators.confirmed_swing_lows(series(5, 4, 3, 3, 3, 4, 5, 6), side_bars=2)
    assert swings["position"].iloc[-1] == 2
    assert swings["previous_position"].isna().all()


def test_no_swing_without_enough_bars_before() -> None:
    assert indicators.confirmed_swing_lows(series(4, 3, 4, 5, 6), 2)["price"].isna().all()


@pytest.mark.parametrize(
    ("later", "expected"),
    [
        ((5, 6, 4), (3, 3, 3)),  # the swing low holds
        ((2, 5, 6), (2, 2, 2)),  # one lower low, then a recovery
        ((5, 4, 1), (3, 3, 1)),  # today is the lowest
    ],
)
def test_lowest_since_swing_low(later: tuple[float, ...], expected: tuple[float, ...]) -> None:
    # The low of 3 is bar 3 and known on bar 5. The 1 before it does not count.
    low = series(1, 9, 4, 3, 5, 5, *later)
    swings = indicators.confirmed_swing_lows(low, side_bars=2)
    lowest = indicators.lowest_since_swing_low(low, swings)
    assert_values(lowest, *[NAN] * 5, 3, *expected)


def test_lowest_since_swing_low_starts_again_at_a_new_swing_low() -> None:
    low = series(9, 5, 9, 4, 9, 8, 9, 7.5)
    lowest = indicators.lowest_since_swing_low(low, indicators.confirmed_swing_lows(low, 1))
    # Known on bars 2, 4 and 6: the swing lows 5, 4 and 8. Bar 3 is below the first.
    assert_values(lowest, NAN, NAN, 5, 4, 4, 4, 8, 7.5)


def test_lowest_since_swing_low_is_the_minimum_from_its_bar() -> None:
    random = np.random.default_rng(7)
    low = series(*(100 + random.normal(0, 1, 400).cumsum()))
    swings = indicators.confirmed_swing_lows(low, side_bars=5)
    expected = [
        NAN if np.isnan(position) else low.iloc[int(position) : day + 1].min()
        for day, position in enumerate(swings["position"])
    ]
    assert_values(indicators.lowest_since_swing_low(low, swings), *expected)


def test_lowest_since_swing_low_without_a_swing_low() -> None:
    low = series(4, 3, 4, 5, 6)
    lowest = indicators.lowest_since_swing_low(low, indicators.confirmed_swing_lows(low, 2))
    assert lowest.isna().all()


def test_values_at_positions() -> None:
    assert_values(indicators.values_at(series(7, 8, 9), series(NAN, 0, 1)), NAN, 7, 8)


def test_weekly_values_with_a_holiday_and_a_partial_week() -> None:
    days = [
        *["2024-03-18", "2024-03-22"],  # Monday and Friday
        *["2024-03-25", "2024-03-28"],  # Friday was a holiday: the week ends on Thursday
        *["2024-04-01", "2024-04-02"],  # the current week, still open
    ]
    close = pd.Series([1.0, 10.0, 2.0, 20.0, 60.0, 30.0], index=pd.DatetimeIndex(days))
    assert indicators.week_numbers(pd.DatetimeIndex(close.index)).tolist() == [0, 0, 1, 1, 2, 2]
    assert indicators.weekly_closes(close).to_list() == [10, 20, 30]
    # Two completed weeks and today's close: (10 + 20 + 60) / 3, then (10 + 20 + 30) / 3.
    assert_values(indicators.weekly_average_to_date(close, 3), NAN, NAN, NAN, NAN, 30, 20)
    # Mean of the two weeks that ended one week before the current one.
    assert_values(indicators.completed_weekly_average(close, 2, 1), NAN, NAN, NAN, NAN, 15, 15)
    assert_values(indicators.completed_weekly_average(close, 1, 2), NAN, NAN, NAN, NAN, 10, 10)


def test_a_week_belongs_to_one_calendar_week_across_new_year() -> None:
    dates = pd.DatetimeIndex(["2024-12-30", "2025-01-02", "2025-01-05", "2025-01-06"])
    assert np.array_equal(indicators.week_numbers(dates), [0, 0, 0, 1])


def test_average_true_range_by_hand() -> None:
    bars = pd.DataFrame(
        {
            "high": series(11, 12, 15, 11, 12),
            "low": series(9, 10, 13, 10, 8),
            "close": series(10, 11, 14, 10, 9),
        }
    )
    # The true ranges after the first bar: 12 - 10 = 2; 15 - 11 = 4, from the close before;
    # 14 - 10 = 4, down from the close before; 12 - 8 = 4.
    # The mean of the first two is 3, then (3 + 4) / 2 = 3.5 and (3.5 + 4) / 2 = 3.75.
    assert_values(indicators.average_true_range(bars, 2), NAN, NAN, 3, 3.5, 3.75)
    assert indicators.average_true_range(bars.iloc[:2], 2).isna().all()
