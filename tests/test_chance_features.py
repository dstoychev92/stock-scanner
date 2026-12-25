"""The features of the chance of gain: hand calculations, short histories and no look-ahead."""

import numpy as np
import pandas as pd
import pytest

from stock_scanner import indicators
from stock_scanner.chance.features import (
    MARKET,
    FeatureUnit,
    feature_registry,
    feature_values,
    stock_features,
)
from stock_scanner.config import Settings
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals.definitions import SIGNALS
from tests.chance_helpers import random_market
from tests.helpers import bars_from_closes, tune
from tests.test_universe_signals import random_bars


def features_of(closes: list[float], settings: Settings, **values: object) -> pd.DataFrame:
    bars = bars_from_closes(closes, **values)
    benchmark = bars_from_closes([100.0] * len(closes))
    return stock_features(adjusted_bars(bars), benchmark["adj_close"], settings)


@pytest.fixture
def short(settings: Settings) -> Settings:
    """Periods of a few sessions, so that every value can be calculated by hand."""
    settings = tune(settings, "signals", sma_short=2, sma_medium=3, sma_long=4)
    settings = tune(settings, "signals.breakout", year_high_sessions=4, volume_sessions=2)
    settings = tune(settings, "signals.relative_strength", benchmark_sessions=2)
    settings = tune(settings, "universe.filters", min_history_sessions=4)
    return tune(
        settings,
        "chance.features",
        return_sessions=[1, 3],
        volatility_sessions=2,
        base_sessions=3,
        long_range_sessions=5,
    )


def test_registry(settings: Settings) -> None:
    registry = feature_registry(settings)
    assert list(registry)[-len(SIGNALS) :] == list(SIGNALS)
    assert all(entry.id == name for name, entry in registry.items())
    assert all(entry.name and entry.description.endswith(".") for entry in registry.values())
    flags = [name for name, entry in registry.items() if entry.unit == FeatureUnit.FLAG]
    assert flags == list(SIGNALS)
    # What must not be in it: a price, a ticker or a sector.
    assert not {"close", "ticker", "sector", "price"} & set(registry)


def test_hand_calculated(short: Settings) -> None:
    closes = [10.0, 20.0, 16.0, 12.0, 8.0, 10.0, 14.0]
    frame = features_of(closes, short, volumes={-1: 3000, -2: 2000})
    last = frame.iloc[-1]
    assert last["close_to_sma_short"] == pytest.approx(14 / 12 - 1)
    assert last["close_to_sma_medium"] == pytest.approx(14 / (32 / 3) - 1)
    assert last["close_to_sma_long"] == pytest.approx(14 / 11 - 1)
    assert last["sma_short_to_medium"] == pytest.approx(12 / (32 / 3) - 1)
    assert last["sma_medium_to_long"] == pytest.approx((32 / 3) / 11 - 1)
    assert last["return_1"] == pytest.approx(0.4)
    assert last["return_3"] == pytest.approx(14 / 12 - 1)
    # Last four closes: 12, 8, 10, 14. Last five: 16, 12, 8, 10, 14.
    assert last["from_year_high"] == 0
    assert last["from_year_low"] == pytest.approx(0.75)
    assert last["from_long_high"] == pytest.approx(14 / 16 - 1)
    # 3000 against the mean of 1000 and 2000 on the two days before.
    assert last["volume_ratio"] == pytest.approx(2.0)
    # The changes were +25% and +40%.
    assert last["volatility"] == pytest.approx(0.15 / np.sqrt(2))
    assert last["strength"] == pytest.approx(0.75)  # The benchmark did not move.
    # 16 was the last higher close, four sessions before.
    assert last["since_higher_close"] == 4
    # The base is 12, 8, 10; the five closes before the day lie between 8 and 20.
    assert last["base_position"] == pytest.approx((10 - 8) / (20 - 8))
    assert last["base_width"] == pytest.approx((12 - 8) / 10)
    assert last["above_base"] == pytest.approx(14 / 12 - 1)


def test_values_of_the_indicators(settings: Settings) -> None:
    bars = adjusted_bars(random_bars(5))
    frame = stock_features(bars, bars["close"], settings)
    rsi = indicators.relative_strength_index(bars["close"], 14)
    macd = indicators.macd(bars["close"], 12, 26, 9)
    pd.testing.assert_series_equal(frame["rsi"], rsi, check_names=False)
    expected = macd["histogram"] / bars["close"]
    pd.testing.assert_series_equal(frame["macd_histogram"], expected, check_names=False)
    assert frame["strength"].dropna().eq(0).all()  # Compared with itself.


def test_scale_does_not_matter(settings: Settings) -> None:
    raw = random_bars(3)
    prices = ["open", "high", "low", "close", "adj_close"]
    dear = raw.assign(**(raw[prices] * 7))
    benchmark = random_bars(9)["adj_close"]
    cheap, other = (stock_features(adjusted_bars(b), benchmark, settings) for b in (raw, dear))
    pd.testing.assert_frame_equal(cheap, other, rtol=1e-9)


@pytest.mark.parametrize(
    ("closes", "expected"),
    [
        ([5, 4, 3], [1, 1, 1]),
        ([3, 4, 5], [1, 2, 3]),  # Never higher: all sessions so far and the day.
        ([5, 3, 4, 4, 5], [1, 1, 2, 3, 5]),  # An equal close is not above.
        ([9, 1, 1, 1, 1, 1], [1, 1, 2, 3, 4, 4]),  # At most 4.
    ],
)
def test_sessions_since_a_higher_close(closes: list[float], expected: list[int]) -> None:
    series = pd.Series(closes, dtype=float)
    assert indicators.sessions_since_higher(series, 4).tolist() == [min(n, 4) for n in expected]


def test_short_history_is_missing(settings: Settings) -> None:
    frame = features_of([100.0 + day for day in range(260)], settings)
    first = frame.apply(lambda column: column.first_valid_index())
    position = {name: frame.index.get_loc(day) for name, day in first.dropna().items()}
    assert position["close_to_sma_long"] == 199
    assert position["return_250"] == 250
    assert position["from_year_high"] == 251
    assert position["from_long_high"] == 249  # From the first day on which a stock is rated.
    assert position["base_position"] == 249
    assert position["base_width"] == 120
    assert position["since_higher_close"] == 0


def test_what_cannot_be_divided_is_missing(settings: Settings) -> None:
    flat = features_of([50.0] * 300, settings, volumes=dict.fromkeys(range(300), 0.0))
    assert np.isnan(flat["volume_ratio"].iloc[-1])
    assert np.isnan(flat["base_position"].iloc[-1])
    assert flat["base_width"].iloc[-1] == flat["volatility"].iloc[-1] == 0


def test_no_look_ahead(settings: Settings) -> None:
    """Other bars after a day, or none, change no value up to it."""
    benchmark = adjusted_bars(random_bars(9))["close"]
    for seed in range(3):
        bars = adjusted_bars(random_bars(seed))
        other = adjusted_bars(random_bars(seed + 50))
        full = stock_features(bars, benchmark, settings)
        assert full.notna().any().all()
        for end in (130, 251, 400, 505, 640):
            replaced = pd.concat([bars.iloc[:end], other.iloc[end:]])
            later_benchmark = pd.concat([benchmark.iloc[:end], benchmark.iloc[end:] * 3])
            changed = stock_features(replaced, later_benchmark, settings)
            assert not changed.iloc[end:].equals(full.iloc[end:])
            pd.testing.assert_frame_equal(changed.iloc[:end], full.iloc[:end], rtol=1e-12)
            cut = stock_features(bars.iloc[:end], benchmark.iloc[:end], settings)
            pd.testing.assert_frame_equal(cut, full.iloc[:end], rtol=1e-12, check_freq=False)


def test_values_of_stock_days(settings: Settings) -> None:
    analysis = random_market(settings)
    rows, columns = np.array([600, 300, 600, 699]), np.array([1, 0, 5, 1])
    market = analysis.conditions["score"]
    values = feature_values(analysis, market, rows, columns, settings)
    names = list(feature_registry(settings))
    benchmark = adjusted_bars(analysis.benchmark_bars)["close"]
    for case, (row, column) in enumerate(zip(rows, columns, strict=True)):
        ticker = analysis.signals.eligible.columns[column]
        alone = stock_features(adjusted_bars(analysis.bars[ticker]), benchmark, settings)
        for name in alone:
            expected = np.float32(alone[name].iloc[row])
            np.testing.assert_equal(values[case, names.index(name)], expected)
        for signal, active in analysis.signals.active.items():
            assert values[case, names.index(signal)] == active.iloc[row, column]
        np.testing.assert_equal(values[case, names.index(MARKET)], np.float32(market.iloc[row]))
