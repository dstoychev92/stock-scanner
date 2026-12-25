"""The rules of the buy signals and of the warning signs, one function each.

Each takes adjusted bars or indicator series of one ticker and returns a boolean
series: whether the signal is active on each day, judged with data up to that day.
Comparisons with missing values are False, so a short history gives no signal.

A warning sign is the mirror image of a buy signal: the rule of that signal on the negated prices
or returns, for which "above" means "below" and "rising" means "falling".
"""

import numpy as np
import pandas as pd

from stock_scanner.config import (
    BreakoutSettings,
    MomentumSettings,
    PullbackSettings,
    RelativeStrengthSettings,
    TrendSettings,
    VolumeSettings,
)
from stock_scanner.indicators import (
    completed_weekly_average,
    crossed_above,
    occurred_within,
    up_down_volume,
    usual_volume,
    values_at,
    weekly_average_to_date,
)

# Trend


def uptrend(
    close: pd.Series, sma_medium: pd.Series, sma_long: pd.Series, settings: TrendSettings
) -> pd.Series:
    """T1: close > medium average > long average, and the long average has risen."""
    rising = sma_long > sma_long.shift(settings.rising_sessions)
    return (close > sma_medium) & (sma_medium > sma_long) & rising


def golden_cross(sma_medium: pd.Series, sma_long: pd.Series, settings: TrendSettings) -> pd.Series:
    """T2: the medium average recently crossed above the long one and is still above it."""
    crossed = crossed_above(sma_medium, sma_long)
    return occurred_within(crossed, settings.golden_cross_sessions) & (sma_medium > sma_long)


def downtrend(
    close: pd.Series, sma_medium: pd.Series, sma_long: pd.Series, settings: TrendSettings
) -> pd.Series:
    """W1: close < medium average < long average, and the long average has fallen."""
    return uptrend(-close, -sma_medium, -sma_long, settings)


def death_cross(sma_medium: pd.Series, sma_long: pd.Series, settings: TrendSettings) -> pd.Series:
    """W2: the medium average recently crossed below the long one and is still below it."""
    return golden_cross(-sma_medium, -sma_long, settings)


def structure_turn(
    close: pd.Series, swing_lows: pd.DataFrame, swing_highs: pd.DataFrame
) -> pd.Series:
    """T3: a higher swing low, and a close above the latest swing high."""
    higher_low = swing_lows["price"] > swing_lows["previous_price"]
    return higher_low & (close > swing_highs["price"])


def weekly_uptrend(close: pd.Series, settings: TrendSettings) -> pd.Series:
    """T4: close above the weekly average, which is above its value some weeks ago."""
    weeks = settings.weekly_average_weeks
    average = weekly_average_to_date(close, weeks)
    earlier = completed_weekly_average(close, weeks, settings.weekly_rising_weeks)
    return (close > average) & (average > earlier)


def weekly_downtrend(close: pd.Series, settings: TrendSettings) -> pd.Series:
    """W3: close below the weekly average, which is below its value some weeks ago."""
    return weekly_uptrend(-close, settings)


# Breakout


def previous_highest_close(close: pd.Series, sessions: int) -> pd.Series:
    """Return the highest close of the previous `sessions` sessions, today left out."""
    return close.shift(1).rolling(sessions).max()


def breakout(
    close: pd.Series, volume: pd.Series, level: pd.Series, settings: BreakoutSettings
) -> pd.Series:
    """B1: close above the breakout level on high volume.

    Without any trading in the previous sessions no volume counts as high.
    """
    usual = usual_volume(volume, settings.volume_sessions)
    high_volume = (volume >= settings.volume_factor * usual) & (usual > 0)
    return (close > level) & high_volume


def breakdown(close: pd.Series, volume: pd.Series, settings: BreakoutSettings) -> pd.Series:
    """W4: close below the lowest close of the previous sessions on high volume."""
    level = previous_highest_close(-close, settings.high_sessions)
    return breakout(-close, volume, level, settings)


def year_high(close: pd.Series, settings: BreakoutSettings) -> pd.Series:
    """B2: close above every close of the previous year."""
    return close > previous_highest_close(close, settings.year_high_sessions)


def year_low(close: pd.Series, settings: BreakoutSettings) -> pd.Series:
    """W5: close below every close of the previous year. The market conditions count it too."""
    return year_high(-close, settings)


def latest_breakout(
    breakouts: pd.Series, levels: pd.Series, settings: BreakoutSettings
) -> pd.DataFrame:
    """Return per day the breakout that a retest on that day refers to.

    That is the most recent one whose age is in the allowed range.

    Returns:
        A frame with `age` (sessions since the breakout) and `level`; NaN without one.
    """
    numbers = pd.Series(np.arange(len(breakouts), dtype=float), index=breakouts.index)
    positions = numbers.where(breakouts).ffill().shift(settings.retest_min_sessions)
    positions = positions.where(numbers - positions <= settings.retest_max_sessions)
    return pd.DataFrame({"age": numbers - positions, "level": values_at(levels, positions)})


def retest(bars: pd.DataFrame, latest: pd.DataFrame, settings: BreakoutSettings) -> pd.Series:
    """B3: after a breakout the price came back to its level, held it and turns up.

    Args:
        bars: Adjusted bars.
        latest: The result of `latest_breakout`.
        settings: Breakout settings.
    """
    level = latest["level"]
    lowest_low = _lowest_since(bars["low"], latest["age"], settings.retest_max_sessions)
    lowest_close = _lowest_since(bars["close"], latest["age"], settings.retest_max_sessions)
    came_back = lowest_low <= (1 + settings.retest_tolerance) * level
    held = lowest_close >= (1 - settings.retest_tolerance) * level
    return came_back & held & _above_previous_high(bars)


def _lowest_since(values: pd.Series, ages: pd.Series, max_age: int) -> pd.Series:
    """Return per day the lowest of the last `age` values; NaN where the age is NaN."""
    padded = np.concatenate([np.full(max_age - 1, np.nan), values.to_numpy(dtype=float)])
    newest_first = np.lib.stride_tricks.sliding_window_view(padded, max_age)[:, ::-1]
    running_lowest = np.minimum.accumulate(newest_first, axis=1)
    known = ages.notna().to_numpy()
    result = np.full(len(values), np.nan)
    result[known] = running_lowest[known, ages.to_numpy()[known].astype(int) - 1]
    return pd.Series(result, index=values.index)


# Pullback


def pullback(
    bars: pd.DataFrame, in_uptrend: pd.Series, average: pd.Series, settings: PullbackSettings
) -> pd.Series:
    """P1 and P2: in an uptrend (T1) the low touched the average, and the price turns up."""
    touched = (bars["low"] - average).abs() <= settings.touch_tolerance * average
    recently = occurred_within(touched, settings.touch_sessions)
    return in_uptrend & recently & _above_previous_high(bars)


def _above_previous_high(bars: pd.DataFrame) -> pd.Series:
    return bars["close"] > bars["high"].shift(1)


# Momentum


def oversold_recovery(rsi: pd.Series, settings: MomentumSettings) -> pd.Series:
    """M1: the RSI recently crossed above the oversold level."""
    return occurred_within(crossed_above(rsi, settings.rsi_oversold), settings.rsi_cross_sessions)


def bullish_divergence(
    rsi: pd.Series, swing_lows: pd.DataFrame, settings: MomentumSettings
) -> pd.Series:
    """M2: two recent swing lows, the later one lower in price but higher in RSI."""
    oldest_allowed = np.arange(len(rsi)) - settings.divergence_sessions + 1
    # The latest swing low comes after the previous one, so it is recent as well.
    recent = swing_lows["previous_position"] >= oldest_allowed
    lower_price = swing_lows["price"] < swing_lows["previous_price"]
    higher_rsi = values_at(rsi, swing_lows["position"]) > values_at(
        rsi, swing_lows["previous_position"]
    )
    return recent & lower_price & higher_rsi


def macd_cross(macd_lines: pd.DataFrame, settings: MomentumSettings) -> pd.Series:
    """M3: the MACD line recently crossed above its signal line."""
    crossed = crossed_above(macd_lines["line"], macd_lines["signal"])
    return occurred_within(crossed, settings.macd_cross_sessions)


def macd_cross_above_zero(macd_lines: pd.DataFrame) -> pd.Series:
    """Return per day whether the latest MACD cross happened above zero; NA before the first."""
    crossed = crossed_above(macd_lines["line"], macd_lines["signal"])
    return (macd_lines["line"] > 0).astype("boolean").where(crossed).ffill()


# Volume


def obv_high(obv: pd.Series, settings: VolumeSettings) -> pd.Series:
    """V1: on-balance volume is at its high; a total that never moved has no high."""
    window = obv.rolling(settings.obv_high_sessions)
    highest = window.max()
    return (obv >= highest) & (highest > window.min())


def up_volume_dominates(close: pd.Series, volume: pd.Series, settings: VolumeSettings) -> pd.Series:
    """V2: volume on up days is well above volume on down days."""
    totals = up_down_volume(close, volume, settings.up_down_sessions)
    # As a product: with no down-day volume any up-day volume is enough.
    return totals["up"] > settings.min_up_down_ratio * totals["down"]


def down_volume_dominates(
    close: pd.Series, volume: pd.Series, settings: VolumeSettings
) -> pd.Series:
    """W6: volume on down days is well above volume on up days."""
    return up_volume_dominates(-close, volume, settings)


# Relative strength


def relative_strength(
    returns: pd.DataFrame,
    beats_benchmark: pd.DataFrame,
    eligible: pd.DataFrame,
    settings: RelativeStrengthSettings,
) -> pd.DataFrame:
    """R1: among the best eligible stocks of the day, and better than the benchmark.

    All frames are dates x tickers. Stocks with equal returns share the better rank.

    Args:
        returns: Return over the ranking period.
        beats_benchmark: Whether the return over the shorter period beat the benchmark's.
        eligible: Whether the stock passes the universe filters.
        settings: Relative strength settings.
    """
    ranked = returns.where(eligible)
    ranks = ranked.rank(axis=1, ascending=False, method="min")
    share = ranks.div(ranked.count(axis=1), axis=0)
    return (share <= settings.top_share) & beats_benchmark


def relative_weakness(
    returns: pd.DataFrame,
    trails_benchmark: pd.DataFrame,
    eligible: pd.DataFrame,
    settings: RelativeStrengthSettings,
) -> pd.DataFrame:
    """W7: among the weakest eligible stocks of the day, and worse than the benchmark.

    Args:
        returns: Return over the ranking period.
        trails_benchmark: Whether the return over the shorter period was below the benchmark's.
        eligible: Whether the stock passes the universe filters.
        settings: Relative strength settings; the weakest share is as large as the strongest one.
    """
    return relative_strength(-returns, trails_benchmark, eligible, settings)
