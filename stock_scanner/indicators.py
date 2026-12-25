"""Technical indicators: pure functions on series of daily values.

Every function returns a whole series, and the value on a day uses only values up
to and including that day. Where the history is too short the result is NaN.
"""

import numpy as np
import pandas as pd

RSI_NEUTRAL = 50.0
RSI_MAX = 100.0
SWING_COLUMNS = ["price", "position", "previous_price", "previous_position"]


def simple_moving_average(values: pd.Series, sessions: int) -> pd.Series:
    """Return the mean of the last `sessions` values."""
    return values.rolling(sessions).mean()


def return_over(values: pd.Series, sessions: int) -> pd.Series:
    """Return the change from the value `sessions` sessions earlier, as a fraction."""
    return values / values.shift(sessions) - 1


def return_volatility(values: pd.Series, sessions: int) -> pd.Series:
    """Return the standard deviation of the last `sessions` one-day changes, as a fraction."""
    return return_over(values, 1).rolling(sessions).std()


def usual_volume(volume: pd.Series, sessions: int) -> pd.Series:
    """Return the mean volume of the `sessions` sessions before the day, the day left out."""
    return simple_moving_average(volume.shift(1), sessions)


def sessions_since_higher(values: pd.Series, most: int) -> pd.Series:
    """Return how many sessions ago a value was last above that of the day.

    At most `most`. If no earlier value is higher, all earlier sessions and the day count.
    """
    result = np.empty(len(values))
    # The positions of the values that no later one has reached, so the highest comes first.
    higher: list[int] = []
    known = values.tolist()
    for position, value in enumerate(known):
        while higher and known[higher[-1]] <= value:
            higher.pop()
        result[position] = position - higher[-1] if higher else position + 1
        higher.append(position)
    return pd.Series(np.minimum(result, most), index=values.index)


def crossed_above(line: pd.Series, reference: pd.Series | float) -> pd.Series:
    """Return whether `line` is above `reference` after not being above it the day before."""
    distance = line - reference
    return (distance > 0) & (distance.shift(1) <= 0)


def occurred_within(events: pd.Series, sessions: int) -> pd.Series:
    """Return whether an event happened in the last `sessions` sessions, today included."""
    return events.astype(float).rolling(sessions, min_periods=1).max() > 0


def relative_strength_index(close: pd.Series, sessions: int) -> pd.Series:
    """Return the RSI with Wilder's smoothing.

    The first value, at bar `sessions` counted from 0, uses the simple mean of the
    first gains and losses. A price that has not moved at all has a neutral RSI of 50.
    """
    change = close.diff()
    gain = _wilder_average(change.clip(lower=0), sessions)
    loss = _wilder_average(-change.clip(upper=0), sessions)
    moved = gain + loss
    return (RSI_MAX * gain / moved).mask(moved == 0, RSI_NEUTRAL)


def _wilder_average(changes: pd.Series, sessions: int) -> pd.Series:
    """Smooth changes whose first entry is undefined, as there is no day before it."""
    seeded = changes.rolling(sessions).mean()
    seeded.iloc[sessions + 1 :] = changes.iloc[sessions + 1 :]
    return seeded.ewm(alpha=1 / sessions, adjust=False).mean()


def macd(close: pd.Series, fast: int, slow: int, signal: int) -> pd.DataFrame:
    """Return the MACD `line`, its `signal` line and the `histogram` between them.

    The exponential averages start at the first bar. The line is NaN until `slow`
    bars exist and the signal line until `signal` values of the line exist, because
    the averages still depend on the starting value before that.
    """
    line = _exponential_average(close, fast) - _exponential_average(close, slow)
    signal_line = _exponential_average(line, signal)
    line_start = slow - 1
    signal_start = line_start + signal - 1
    line.iloc[:line_start] = np.nan
    signal_line.iloc[:signal_start] = np.nan
    return pd.DataFrame({"line": line, "signal": signal_line, "histogram": line - signal_line})


def _exponential_average(values: pd.Series, sessions: int) -> pd.Series:
    return values.ewm(span=sessions, adjust=False).mean()


def on_balance_volume(close: pd.Series, volume: pd.Series) -> pd.Series:
    """Return the running total of volume, added on up days and subtracted on down days.

    The total starts at 0. An unchanged close or a missing volume adds nothing.
    """
    return (np.sign(close.diff()) * volume).fillna(0.0).cumsum()


def up_down_volume(close: pd.Series, volume: pd.Series, sessions: int) -> pd.DataFrame:
    """Return the total volume on `up` days and on `down` days of the last `sessions` days.

    A day counts as up or down by its close against the previous close. The totals
    are NaN until every day in the window has a previous close.
    """
    change = close.diff()
    known = volume.fillna(0.0).where(change.notna())
    return pd.DataFrame(
        {
            "up": known.where(~(change <= 0), 0.0).rolling(sessions).sum(),
            "down": known.where(~(change >= 0), 0.0).rolling(sessions).sum(),
        }
    )


def confirmed_swing_lows(low: pd.Series, side_bars: int) -> pd.DataFrame:
    """Return, for every day, the latest two swing lows known by that day.

    A swing low is a bar whose low is the lowest of `side_bars` bars on each side; of
    equal lows the first counts. It is known only `side_bars` sessions later.

    Returns:
        A frame with the columns `SWING_COLUMNS`: low and bar number (from 0) of the
        latest and of the previous swing low, NaN where there is none yet.
    """
    before = low.shift(1).rolling(side_bars).min()
    after = low.rolling(side_bars).min().shift(-side_bars)
    return _swings_known_by_day(low, (low < before) & (low <= after), side_bars)


def confirmed_swing_highs(high: pd.Series, side_bars: int) -> pd.DataFrame:
    """Return, for every day, the latest two swing highs known by that day.

    The mirror image of `confirmed_swing_lows`.
    """
    return confirmed_swing_lows(-high, side_bars).assign(
        price=lambda swings: -swings["price"],
        previous_price=lambda swings: -swings["previous_price"],
    )


def lowest_since_swing_low(low: pd.Series, swing_lows: pd.DataFrame) -> pd.Series:
    """Return, for every day, the lowest low from the latest known swing low through that day.

    The bar of the swing low counts, so the result is the price of the swing low until a
    later low goes below it. NaN while no swing low is known.

    Args:
        low: The daily lows.
        swing_lows: What `confirmed_swing_lows` returns for them.
    """
    # Up to the day that confirms it, the swing low itself is the lowest. So only the lows
    # from that day on can go below it, and those are the days with the same swing low.
    since_known = low.groupby(swing_lows["position"]).cummin()
    return since_known.clip(upper=swing_lows["price"])


def _swings_known_by_day(prices: pd.Series, is_swing: pd.Series, side_bars: int) -> pd.DataFrame:
    positions = np.flatnonzero(is_swing.to_numpy())
    known = np.searchsorted(positions + side_bars, np.arange(len(prices)), side="right")
    # Two NaN entries in front stand for "no swing yet" and "no previous swing yet".
    padded_positions = np.concatenate([[np.nan, np.nan], positions])
    padded_prices = np.concatenate([[np.nan, np.nan], prices.to_numpy(dtype=float)[positions]])
    return pd.DataFrame(
        {
            "price": padded_prices[known + 1],
            "position": padded_positions[known + 1],
            "previous_price": padded_prices[known],
            "previous_position": padded_positions[known],
        },
        index=prices.index,
    )[SWING_COLUMNS]


def values_at(values: pd.Series, positions: pd.Series) -> pd.Series:
    """Return `values` at the given bar numbers; NaN where the bar number is NaN."""
    known = positions.notna().to_numpy()
    result = np.full(len(positions), np.nan)
    result[known] = values.to_numpy(dtype=float)[positions.to_numpy()[known].astype(int)]
    return pd.Series(result, index=positions.index)


def week_numbers(dates: pd.DatetimeIndex) -> np.ndarray:
    """Return for every date the number (from 0) of its calendar week, Monday to Sunday.

    Only weeks that contain a date are counted.
    """
    return pd.factorize(dates.to_period("W-SUN"))[0]


def weekly_closes(close: pd.Series) -> pd.Series:
    """Return the last close of every calendar week, indexed by week number."""
    return close.groupby(week_numbers(pd.DatetimeIndex(close.index))).last()


def weekly_average_to_date(close: pd.Series, weeks: int) -> pd.Series:
    """Return per day the mean of the last `weeks` weekly closes.

    The day's own close stands for the current week; the others are completed weeks.
    """
    completed = simple_moving_average(weekly_closes(close), weeks - 1)
    earlier = _of_earlier_week(completed, close, weeks_back=1)
    return (earlier * (weeks - 1) + close) / weeks


def completed_weekly_average(close: pd.Series, weeks: int, weeks_back: int) -> pd.Series:
    """Return per day the mean of `weeks` weekly closes as it stood `weeks_back` weeks ago.

    The last week in that mean is the completed one `weeks_back` (at least 1) weeks
    before the day's week.
    """
    average = simple_moving_average(weekly_closes(close), weeks)
    return _of_earlier_week(average, close, weeks_back)


def _of_earlier_week(weekly: pd.Series, close: pd.Series, weeks_back: int) -> pd.Series:
    numbers = week_numbers(pd.DatetimeIndex(close.index))
    return pd.Series(weekly.shift(weeks_back).to_numpy()[numbers], index=close.index)


def average_true_range(bars: pd.DataFrame, sessions: int) -> pd.Series:
    """Return the average true range with Wilder's smoothing.

    The true range of a day goes from the lower of its low and the close before to the higher
    of its high and the close before. The first value, at bar `sessions` counted from 0, is a
    simple mean, as in `relative_strength_index`.

    Args:
        bars: Bars with `high`, `low` and `close`.
        sessions: The period of the average.
    """
    previous_close = bars["close"].shift(1)
    highest = np.maximum(bars["high"], previous_close)
    lowest = np.minimum(bars["low"], previous_close)
    return _wilder_average(highest - lowest, sessions)
