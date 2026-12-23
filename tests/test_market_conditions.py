"""The market conditions number: every component alone, the total, and no look-ahead."""

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.market_conditions import COMPONENTS, market_conditions, market_day
from stock_scanner.prices.store import PriceStore
from stock_scanner.rating import group_scores, timing_ratings
from stock_scanner.signals.engine import UniverseSignals, compute_universe_signals
from tests.helpers import bars_from_closes, tune
from tests.test_universe_signals import random_bars

FLAT = bars_from_closes([20.0] * 10)


@pytest.fixture
def short(settings: Settings) -> Settings:
    """Averages of 2 and 4 sessions, a "year" of 5, and only the price filter."""
    changed = tune(settings, "signals", sma_short=1, sma_medium=2, sma_long=4)
    changed = tune(changed, "signals.breakout", year_high_sessions=5)
    changed = tune(changed, "market_conditions", volatility_range_sessions=5)
    return tune(
        changed,
        "universe.filters",
        min_traded_value=0,
        traded_value_sessions=1,
        min_history_sessions=1,
    )


def signals_of(stocks: dict[str, Sequence[float]], settings: Settings) -> UniverseSignals:
    bars = {ticker: bars_from_closes(closes) for ticker, closes in stocks.items()}
    return compute_universe_signals(bars, FLAT, settings)


def last_day(
    settings: Settings,
    stocks: dict[str, Sequence[float]] | None = None,
    benchmark: pd.DataFrame = FLAT,
    vix: pd.DataFrame = FLAT,
) -> pd.Series:
    signals = signals_of(stocks or {"A": [20.0] * 10}, settings)
    return market_conditions(signals, benchmark, vix, settings).iloc[-1]


@pytest.mark.parametrize(
    ("closes", "facts"),
    [
        # The last four closes; the averages are over the last two and all four.
        ([10, 10, 20, 30], (True, True, True)),  # 30 > 25 > 17.5
        ([10, 10, 30, 20], (False, True, True)),  # 20 < 25, 20 > 17.5
        ([10, 20, 30, 16], (False, False, True)),  # 16 < 19 < 23
        ([40, 20, 10, 24], (True, True, False)),  # 24 > 23.5 > 17
        ([40, 30, 10, 20], (True, False, False)),  # 15 < 20 < 25
        ([40, 30, 20, 10], (False, False, False)),
    ],
)
def test_index_trend(short: Settings, closes: list[float], facts: tuple[bool, ...]) -> None:
    day = last_day(short, benchmark=bars_from_closes([10.0] * 6 + closes))
    names = ["index_above_sma50", "index_above_sma200", "index_sma50_above_sma200"]
    assert tuple(day[names]) == facts
    assert day["index_trend"] == pytest.approx(100 * sum(facts) / 3)
    assert day["mkt"] == facts[1]


def test_index_trend_is_unknown_without_enough_history(short: Settings) -> None:
    benchmark = bars_from_closes([10.0, 11, 12, 13, 14, 15, 16, 17, 18, 19])
    frame = market_conditions(signals_of({"A": [20.0] * 10}, short), benchmark, FLAT, short)
    assert frame["index_trend"].isna().to_list() == [True] * 3 + [False] * 7
    assert frame["mkt"].isna().to_list() == [True] * 3 + [False] * 7


def test_index_trend_uses_adjusted_closes(short: Settings) -> None:
    # A dividend of half the price: the price falls, the adjusted close rises.
    benchmark = bars_from_closes([20.0] * 9 + [11.0])
    benchmark["adj_close"] = [10.0] * 9 + [11.0]
    assert last_day(short, benchmark=benchmark)["index_trend"] == pytest.approx(100)


def test_breadth(short: Settings) -> None:
    stocks = {
        "BOTH": [10.0] * 9 + [12],
        "LONG_ONLY": [10.0] * 7 + [10, 30, 20],  # average of two 25, of four 17.5
        "NEITHER": [10.0] * 9 + [9],
        "NEITHER2": [10.0] * 9 + [8],
        "TOO_CHEAP": [1.0] * 9 + [2],  # above both, but fails the price filter
    }
    day = last_day(short, stocks)
    assert day["percent_above_sma50"] == 25
    assert day["percent_above_sma200"] == 50
    assert day["breadth"] == 37.5


def test_breadth_without_eligible_stocks(short: Settings) -> None:
    day = last_day(short, {"TOO_CHEAP": [1.0] * 10})
    assert np.isnan(day["breadth"])
    assert np.isnan(day["score"])


def test_highs_and_lows(short: Settings) -> None:
    up, down, equal = [10.0] * 9 + [11], [10.0] * 9 + [9], [10.0] * 10
    cheap = [1.0] * 9 + [0.5]  # a new low, but fails the price filter
    day = last_day(short, {"A": up, "B": up, "C": up, "D": down, "E": equal, "F": cheap})
    assert (day["new_highs"], day["new_lows"], day["highs_lows"]) == (3, 1, 75)
    assert last_day(short, {"D": down})["highs_lows"] == 0
    neither = last_day(short, {"E": equal})
    assert (neither["new_highs"], neither["new_lows"], neither["highs_lows"]) == (0, 0, 50)


def test_a_new_low_is_below_every_close_of_the_window(short: Settings) -> None:
    # The window is the previous five closes: the 7 has left it on the last day.
    assert last_day(short, {"A": [10.0, 10, 10, 7, 10, 10, 10, 10, 10, 8]})["new_lows"] == 1
    assert last_day(short, {"A": [10.0, 10, 10, 10, 7, 10, 10, 10, 10, 8]})["new_lows"] == 0


@pytest.mark.parametrize(
    ("last_closes", "score"),
    [
        ([10, 20, 15, 15, 20], 0),  # at the top
        ([10, 20, 15, 15, 10], 100),  # at the bottom
        ([10, 20, 12, 12, 15], 50),
        ([10, 20, 15, 15, 12.5], 75),
        ([15, 15, 15, 15, 15], 50),  # no range
    ],
)
def test_volatility(short: Settings, last_closes: list[float], score: float) -> None:
    # The 90 lies just before the window of five.
    day = last_day(short, vix=bars_from_closes([90.0] * 5 + last_closes))
    assert day["volatility"] == score
    assert (day["vix_low"], day["vix_high"]) == (min(last_closes), max(last_closes))


def test_a_missing_vix_session_is_carried_forward(short: Settings) -> None:
    vix = bars_from_closes([15.0] * 5 + [10, 20, 15, 14, 12])
    assert last_day(short, vix=vix.iloc[:-1])["vix"] == 14
    assert last_day(short, vix=vix.iloc[:-1])["volatility"] == 60
    assert last_day(short, vix=vix.iloc[:-3])["vix"] == 20  # three sessions old
    too_old = last_day(short, vix=vix.iloc[:-4])
    assert np.isnan(too_old["vix"])
    assert np.isnan(too_old["score"])


def test_vix_bars_on_other_dates_are_ignored(short: Settings) -> None:
    vix = bars_from_closes([15.0] * 5 + [10, 20, 15, 15, 15])
    saturday = vix.iloc[[4]].assign(close=99.0, adj_close=99.0)
    saturday.index = pd.DatetimeIndex([date(2020, 1, 11)], name="date")
    # Monday's bar is missing, so the last known value is Friday's, not Saturday's.
    with_extra = pd.concat([vix.drop(vix.index[5]), saturday]).sort_index()
    signals = signals_of({"A": [20.0] * 10}, short)
    frame = market_conditions(signals, FLAT, with_extra, short)
    assert frame.loc["2020-01-13", "vix"] == 15
    assert frame["vix"].max() == 20
    assert len(frame) == 10


def test_without_volatility_data_there_is_no_number(short: Settings, store: PriceStore) -> None:
    signals = signals_of({"A": [20.0] * 10}, short)
    frame = market_conditions(signals, FLAT, store.load_bars("^VIX"), short)
    day = market_day(frame, frame.index[-1].date(), short.signals)
    assert day.score is None
    assert day.components["volatility"] is None
    assert "VIX range unknown" in day.text


def test_score_and_text(short: Settings) -> None:
    stocks = {"A": [10.0] * 9 + [12], "B": [10.0] * 9 + [9], "C": [10.0] * 9 + [9]}
    benchmark = bars_from_closes([10.0] * 6 + [10, 10, 30, 20])  # two of three facts
    vix = bars_from_closes([15.0] * 5 + [10, 20, 15, 15, 12.5])
    components = [200 / 3, 100 / 3, 100 / 3, 75]

    def on_last_day(settings: Settings) -> pd.DataFrame:
        return market_conditions(signals_of(stocks, settings), benchmark, vix, settings)

    frame = on_last_day(short)
    day = market_day(frame, frame.index[-1].date(), short.signals)
    assert [day.components[name] for name in COMPONENTS] == pytest.approx(components)
    assert day.score == pytest.approx(sum(components) / 4)
    assert day.mkt is True
    assert day.figures["new_lows"] == 2
    assert day.text == (
        "33% of stocks above their 2-day average; index above its 4-day average; "
        "VIX in the lower third of its one-year range"
    )
    weighted = tune(short, "market_conditions.weights", index_trend=0.0, volatility=2.0)
    assert on_last_day(weighted)["score"].iloc[-1] == pytest.approx(
        (100 / 3 + 100 / 3 + 2 * 75) / 4
    )


@pytest.mark.parametrize(
    ("last", "third"), [(10, "lower"), (13, "lower"), (15, "middle"), (17, "upper"), (20, "upper")]
)
def test_text_names_the_third_of_the_range(short: Settings, last: float, third: str) -> None:
    vix = bars_from_closes([15.0] * 5 + [10, 20, 15, 15, last])
    frame = market_conditions(signals_of({"A": [20.0] * 10}, short), FLAT, vix, short)
    day = market_day(frame, frame.index[-1].date(), short.signals)
    assert day.text.endswith(f"VIX in the {third} third of its one-year range")
    assert "index below its 4-day average" in day.text  # equal is not above


def test_no_look_ahead(settings: Settings) -> None:
    bars = {f"S{seed}": random_bars(seed) for seed in range(6)}
    benchmark, vix = random_bars(99), random_bars(98).drop(bars["S0"].index[[400, 500]])

    def compute(end: int) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
        last = bars["S0"].index[end - 1]
        past = {ticker: raw.loc[:last] for ticker, raw in bars.items()}
        signals = compute_universe_signals(past, benchmark.loc[:last], settings)
        market = market_conditions(signals, benchmark.loc[:last], vix.loc[:last], settings)
        weights = settings.rating.group_weights
        return market, timing_ratings(group_scores(signals.active), signals.eligible, weights)

    full_market, full_ratings = compute(700)
    assert full_market["score"].nunique() > 50
    for end in [*range(260, 700, 40), 401, 501]:
        market, ratings = compute(end)
        pd.testing.assert_series_equal(market.iloc[-1], full_market.iloc[end - 1])
        for variant, frame in ratings.items():
            assert full_ratings[variant].notna().any(axis=None)
            pd.testing.assert_series_equal(frame.iloc[-1], full_ratings[variant].iloc[end - 1])
