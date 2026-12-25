"""Every warning sign: the days on which it starts and stops, by hand, and its boundaries."""

from collections.abc import Sequence

import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals.definitions import (
    SIGNALS,
    TICKER_WARNINGS,
    UNIVERSE_WARNING,
    WARNINGS,
)
from stock_scanner.signals.engine import compute_signals, compute_universe_signals
from tests.helpers import bars_from_closes, tune


def days_with(sign: str, raw_bars: pd.DataFrame, settings: Settings) -> list[int]:
    """Return the numbers of the days, from 0, on which a warning sign is active."""
    active = compute_signals(adjusted_bars(raw_bars), settings).warnings[sign]
    return [day for day, is_on in enumerate(active) if is_on]


@pytest.fixture
def short(settings: Settings) -> Settings:
    """Averages over 1, 2 and 4 sessions; the long one must fall from day to day."""
    averages = tune(settings, "signals", sma_short=1, sma_medium=2, sma_long=4)
    return tune(averages, "signals.trend", rising_sessions=1, golden_cross_sessions=2)


def test_the_registry_describes_every_warning_sign() -> None:
    assert list(WARNINGS) == ["W1", "W2", "W3", "W4", "W5", "W6", "W7"]
    assert all(sign.name and sign.description.endswith(".") for sign in WARNINGS.values())
    assert [*TICKER_WARNINGS, UNIVERSE_WARNING] == list(WARNINGS)
    assert not WARNINGS.keys() & SIGNALS.keys()


# W1


def test_w1_starts_and_stops(short: Settings) -> None:
    # day              0  1  2  3  4    5     6     7
    closes = [9, 9, 9, 9, 8, 6, 7, 10]
    # medium average      9  9  9  8.5  7     6.5   8.5
    # long average              9  8.75 8     7.5   7.75
    # Day 4: 8 < 8.5 < 8.75 < 9. Day 5: 6 < 7 < 8 < 8.75. Day 6: 7 is not below 6.5.
    assert days_with("W1", bars_from_closes(closes), short) == [4, 5]


@pytest.mark.parametrize(
    ("closes", "expected"),
    [
        ([5, 9, 9, 5, 4], True),  # 4 < 4.5 < 6.75, down from 7
        ([4, 9, 9, 5, 4], False),  # long average unchanged at 6.75
        ([1, 9, 9, 5, 4], False),  # long average up from 6
        ([9, 1, 1, 7, 6], False),  # medium average 6.5 above the long one, 3.75
        ([9, 9, 5, 3, 4], False),  # close above the medium average, 3.5
        ([9, 9, 5, 4, 4], False),  # close equal to the medium average
    ],
)
def test_w1_conditions(short: Settings, closes: list[float], expected: bool) -> None:
    assert (4 in days_with("W1", bars_from_closes(closes), short)) == expected


def test_w1_with_default_periods(settings: Settings) -> None:
    falling = [500.0 - day for day in range(222)]
    # The average of 200 sessions exists 20 sessions ago only from the 220th bar on.
    assert days_with("W1", bars_from_closes(falling), settings) == [219, 220, 221]


# W2


def test_w2_starts_with_the_cross_and_ends_after_its_sessions(short: Settings) -> None:
    # The medium average falls below the long one on day 4 (7 and 8). That counts for 2 sessions,
    # although it is below on day 6 as well (3.5 and 5.25).
    closes = [9, 9, 9, 9, 5, 4, 3]
    assert days_with("W2", bars_from_closes(closes), short) == [4, 5]


def test_w2_ends_when_the_average_is_above_again(short: Settings) -> None:
    # Medium and long average on day 5: 10 and 9.5.
    assert days_with("W2", bars_from_closes([9, 9, 9, 9, 5, 15]), short) == [4]


def test_w2_within_10_sessions(settings: Settings) -> None:
    closes = [100.0] * 250 + [99.0 - day for day in range(12)]
    assert days_with("W2", bars_from_closes(closes), settings) == list(range(250, 260))


# W3


@pytest.mark.parametrize(
    ("two_weeks_ago", "last_week", "today", "expected"),
    [
        (10, 15, 9, True),  # average 12, down from 12.5
        (10, 15, 10, False),  # average unchanged at 12.5
        (10, 15, 13, False),  # close below the average of 14, but that is up from 12.5
        (19, 15, 16, False),  # average 15.5 is down from 17, but the close is above it
        (19, 15, 15, False),  # close equal to the average
    ],
)
def test_w3_conditions(
    settings: Settings, two_weeks_ago: float, last_week: float, today: float, expected: bool
) -> None:
    weekly = tune(settings, "signals.trend", weekly_average_weeks=2, weekly_rising_weeks=1)
    closes = [two_weeks_ago] * 5 + [last_week] * 5 + [today]
    assert (10 in days_with("W3", bars_from_closes(closes), weekly)) == expected


def test_w3_starts_and_stops(settings: Settings) -> None:
    weekly = tune(settings, "signals.trend", weekly_average_weeks=2, weekly_rising_weeks=1)
    # Monday of the third week starts it (9 < 12 < 12.5); on Wednesday the average is 12.5 again.
    closes = [10] * 5 + [15] * 5 + [9, 8, 10]
    assert days_with("W3", bars_from_closes(closes), weekly) == [10, 11]


def test_w3_with_default_periods(settings: Settings) -> None:
    # The 40-week average 4 weeks ago needs 40 + 3 completed weeks before this one.
    falling = [500.0 - day for day in range(43 * 5 + 2)]
    assert days_with("W3", bars_from_closes(falling), settings) == [215, 216]


# W4


@pytest.mark.parametrize(
    ("closes", "volume", "expected"),
    [
        ([100.0] * 50 + [99.0], 1500, True),  # exactly 1.5 times the average
        ([100.0] * 50 + [99.0], 1499, False),
        ([100.0] * 50 + [100.0], 1500, False),  # equal to the lowest close
        ([100.0] * 49 + [99.0], 1500, False),  # one session short
        ([98.0] + [100.0] * 49 + [99.0], 1500, False),  # lower close 50 sessions ago
        ([98.0] + [100.0] * 50 + [99.0], 1500, True),  # 51 sessions ago
    ],
)
def test_w4(settings: Settings, closes: list[float], volume: float, expected: bool) -> None:
    raw = bars_from_closes(closes, volumes={-1: volume})
    assert days_with("W4", raw, settings) == ([len(closes) - 1] if expected else [])


def test_w4_lasts_only_while_new_lows_come_with_volume(settings: Settings) -> None:
    # Day 50 is a breakdown, day 51 a lower close on usual volume, day 52 a higher close.
    raw = bars_from_closes([100.0] * 50 + [99.0, 98.0, 99.0], volumes={50: 2000, 52: 2000})
    assert days_with("W4", raw, settings) == [50]


# W5


def test_w5_starts_and_stops(settings: Settings) -> None:
    # 252 closes come before the first day that can be a low. A repeated low is no new one.
    closes = [100.0] * 252 + [99.0, 99.0, 98.0, 99.0]
    assert days_with("W5", bars_from_closes(closes), settings) == [252, 254]
    assert days_with("W5", bars_from_closes(closes[1:253]), settings) == []


# W6


@pytest.mark.parametrize(
    ("down_volume", "sessions", "expected"),
    [
        (1200, 51, False),  # exactly 1.2
        (1201, 51, True),
        (1201, 50, False),  # the first day has no previous close
    ],
)
def test_w6_ratio(settings: Settings, down_volume: float, sessions: int, expected: bool) -> None:
    # Down and up days in turn, 25 of each in 50 sessions.
    closes = [100.0 - day % 2 for day in range(sessions)]
    volumes = {day: down_volume for day in range(1, sessions, 2)}
    found = days_with("W6", bars_from_closes(closes, volumes=volumes), settings)
    assert (sessions - 1 in found) == expected


def test_w6_starts_and_stops(settings: Settings) -> None:
    three_days = tune(settings, "signals.volume", up_down_sessions=3)
    # Per day down, down, up, up, down with 1000 shares each. The last three days from day 3 on:
    # 2 of 3 down, then 1 of 3, then 1 of 3.
    closes = [10, 9, 8, 9, 10, 9]
    assert days_with("W6", bars_from_closes(closes), three_days) == [3]


def test_w6_without_up_days(settings: Settings) -> None:
    assert days_with("W6", bars_from_closes([200.0 - day for day in range(51)]), settings) == [50]
    assert days_with("W6", bars_from_closes([100.0] * 51), settings) == []


# W7


@pytest.fixture
def lenient(settings: Settings) -> Settings:
    """Only the price filter is left, so that short series can be eligible."""
    return tune(
        settings,
        "universe.filters",
        min_traded_value=0,
        traded_value_sessions=1,
        min_history_sessions=1,
    )


def drop(percent: float, then: Sequence[float] = ()) -> pd.DataFrame:
    """A flat price that falls on day 126: the same return over 3 and 6 months."""
    return bars_from_closes([100.0] * 126 + [100.0 - percent, *then])


def ten_stocks() -> dict[str, pd.DataFrame]:
    return {f"S{percent}": drop(percent) for percent in range(1, 11)}


def weakest(
    bars: dict[str, pd.DataFrame], benchmark: pd.DataFrame, settings: Settings
) -> list[str]:
    signs = compute_universe_signals(bars, benchmark, settings).warnings["W7"].iloc[-1]
    return list(signs[signs].index)


def test_w7_takes_the_bottom_20_percent(lenient: Settings) -> None:
    assert weakest(ten_stocks(), drop(0), lenient) == ["S9", "S10"]


def test_w7_must_do_worse_than_the_benchmark(lenient: Settings) -> None:
    assert weakest(ten_stocks(), drop(9), lenient) == ["S10"]
    assert weakest(ten_stocks(), drop(10), lenient) == []


def test_w7_ranks_only_eligible_stocks(lenient: Settings) -> None:
    bars = ten_stocks()
    prices = ["open", "high", "low", "close"]
    # Its return is unchanged, but the price is now 0.90. Nine are left: 2 / 9 > 20%.
    bars["S10"] = bars["S10"].assign(**(bars["S10"][prices] / 100))
    assert weakest(bars, drop(0), lenient) == ["S9"]


def test_w7_needs_126_sessions_before(lenient: Settings) -> None:
    whole = tune(lenient, "signals.relative_strength", top_share=1.0)
    assert weakest({"A": drop(5)}, drop(0), whole) == ["A"]
    assert weakest({"A": drop(5).iloc[1:]}, drop(0), whole) == []


def test_w7_starts_and_stops(lenient: Settings) -> None:
    # B is the weaker one on day 126. On day 127 it is back above A.
    half = tune(lenient, "signals.relative_strength", top_share=0.5)
    bars = {"A": drop(5, then=[95.0]), "B": drop(10, then=[99.0])}
    benchmark = drop(0, then=[100.0])
    signs = compute_universe_signals(bars, benchmark, half).warnings["W7"]
    assert not signs.iloc[:126].any(axis=None)
    assert signs.iloc[126].to_dict() == {"A": False, "B": True}
    assert signs.iloc[127].to_dict() == {"A": True, "B": False}
