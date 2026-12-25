"""Group scores, strategy ratings, the best strategy and the colour, by hand."""

import math
from collections.abc import Collection

import numpy as np
import pandas as pd
import pytest

from stock_scanner.config import ComponentMode, ComponentSettings, Settings
from stock_scanner.rating import (
    AdjustedRating,
    adjusted_rating,
    best_strategy,
    component_scores,
    group_scores,
    quality_share,
    rating_color,
    signs_ratings,
    strategy_rating,
)
from stock_scanner.signals.definitions import SIGNALS, SignalGroup
from stock_scanner.strategies import ORDERS, STRATEGIES, ListOrder, Strategy, rating_name
from tests.helpers import tune

DATES = pd.DatetimeIndex(["2024-06-14"], name="date")


def one_day(values: dict[str, object]) -> pd.DataFrame:
    return pd.DataFrame({name: [value] for name, value in values.items()}, index=DATES)


def active_signals(stocks: dict[str, Collection[str]]) -> dict[str, pd.DataFrame]:
    return {
        signal: one_day({ticker: signal in on for ticker, on in stocks.items()})
        for signal in SIGNALS
    }


def scores_of(*signals: str) -> dict[str, float]:
    groups = group_scores(active_signals({"A": signals}))
    return {str(group): frame["A"].iloc[0] for group, frame in groups.items()}


def test_group_scores_with_no_and_all_signals() -> None:
    assert scores_of() == dict.fromkeys(SignalGroup, 0.0)
    assert scores_of(*SIGNALS) == dict.fromkeys(SignalGroup, 100.0)


@pytest.mark.parametrize(
    ("signals", "group", "score"),
    [
        (["T1", "T4"], "trend", 50),
        (["T1", "T2", "T3"], "trend", 75),
        (["B2"], "breakout", 100 / 3),
        (["B1", "B3"], "breakout", 200 / 3),
        (["P2"], "pullback", 50),
        (["M1"], "momentum", 100 / 3),
        (["V1"], "volume", 50),
        (["R1"], "relative_strength", 100),
    ],
)
def test_a_group_score_is_the_share_of_its_signals(
    signals: list[str], group: str, score: float
) -> None:
    expected = {**dict.fromkeys(map(str, SignalGroup), 0.0), group: score}
    assert scores_of(*signals) == pytest.approx(expected)


def signs_of(settings: Settings, *signals: str) -> list[float]:
    """Return the signs part of the three ratings of a stock with these active signals."""
    ratings = signs_ratings(
        active_signals({"A": signals}), one_day({"A": True}), settings.strategies
    )
    assert list(ratings) == list(Strategy)
    return [frame["A"].iloc[0] for frame in ratings.values()]


@pytest.mark.parametrize(
    ("signals", "expected"),
    [
        ([], [0, 0, 0]),
        (list(SIGNALS), [100, 100, 100]),
        # Short: trigger 0, uptrend 100, volume 100 (one of two is enough).
        # Medium: uptrend 50, entry 0, strength 0, volume 50. Long: trend 50, 0, volume 50.
        (["T1", "V1"], [(100 + 100) / 4, (2 * 50 + 50) / 6, (2 * 50 + 50) / 4]),
        # Short: only the trigger, however many of its signals. Medium and long: nothing.
        (["P2", "M1", "M3"], [2 * 100 / 4, 0, 0]),
        # Medium: uptrend 100, entry 100, strength 100, volume 0. Long: trend 50, strength 100.
        (["T1", "T3", "B1", "B2", "R1"], [25, 500 / 6, (2 * 50 + 100) / 4]),
        # A golden cross is an entry of the medium term; the weekly trend counts for the long one.
        (["T2", "T4"], [0, 2 * 100 / 6, 2 * 50 / 4]),
    ],
)
def test_signs_parts_by_hand(settings: Settings, signals: list[str], expected: list[float]) -> None:
    assert signs_of(settings, *signals) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("mode", "signals", "score"),
    [
        ("any", [], 0),
        ("any", ["B2"], 100),
        ("any", ["B1", "B2", "B3"], 100),
        ("share", [], 0),
        ("share", ["B2"], 100 / 3),
        ("share", ["B1", "B3", "V1"], 200 / 3),
        ("share", ["B1", "B2", "B3"], 100),
    ],
)
def test_the_two_modes_of_a_component(
    settings: Settings, mode: str, signals: list[str], score: float
) -> None:
    component = ComponentSettings(weight=1, mode=ComponentMode(mode), signals=["B1", "B2", "B3"])
    short = settings.strategies.short_term.model_copy(update={"components": {"uptrend": component}})
    scores = component_scores(active_signals({"A": signals}), short)
    assert scores["uptrend"]["A"].iloc[0] == pytest.approx(score)


def test_changed_weights_of_the_components(settings: Settings) -> None:
    path = "strategies.long_term.components"
    changed = tune(settings, f"{path}.long_trend", weight=3.0)
    changed = tune(changed, f"{path}.accumulation", weight=0.0)
    # Trend 50, strength 100, accumulation 100 without weight.
    assert signs_of(changed, "T4", "R1", "V1", "V2")[2] == pytest.approx((3 * 50 + 100) / 4)


def test_not_eligible_has_no_rating(settings: Settings) -> None:
    active = active_signals({"IN": [], "OUT": list(SIGNALS)})
    eligible = one_day({"IN": True, "OUT": False})
    for signs in signs_ratings(active, eligible, settings.strategies).values():
        assert signs["IN"].iloc[0] == 0
        assert np.isnan(signs["OUT"].iloc[0])


LONG_SCORES = {"long_trend": 50.0, "relative_strength": 100.0, "accumulation": 0.0}


def test_rating_with_company_quality(settings: Settings) -> None:
    rating = strategy_rating(LONG_SCORES, settings.strategies.long_term, 80.0)
    # Signs (2 x 50 + 100 + 0) / 4 = 50, half of the rating; quality 80 is the other half.
    assert rating.signs == 50
    assert rating.rating == 65
    assert rating.contributions == {
        "long_trend": 12.5,
        "relative_strength": 12.5,
        "accumulation": 0,
    }
    assert (rating.quality_points, rating.signs_only) == (40, False)


def test_rating_without_company_quality_is_its_signs_part(settings: Settings) -> None:
    rating = strategy_rating(LONG_SCORES, settings.strategies.long_term, None)
    assert rating.rating == rating.signs == 50
    assert rating.contributions == {"long_trend": 25, "relative_strength": 25, "accumulation": 0}
    assert (rating.quality_points, rating.signs_only) == (0, True)


def test_a_rating_in_which_quality_has_no_weight_misses_nothing(settings: Settings) -> None:
    scores = {"entry_trigger": 100.0, "uptrend": 0.0, "volume": 100.0}
    without, bad = (
        strategy_rating(scores, settings.strategies.short_term, quality) for quality in (None, 5.0)
    )
    assert without == bad
    assert (bad.rating, bad.signs_only, bad.quality_points) == (75, False, 0)


@pytest.mark.parametrize("quality", [None, 0.0, 37.3, 100.0])
@pytest.mark.parametrize("strategy", list(Strategy))
def test_what_is_added_makes_the_rating(
    settings: Settings, strategy: Strategy, quality: float | None
) -> None:
    own = settings.strategies.of(strategy)
    scores = {name: 100 / (1 + position) for position, name in enumerate(own.components)}
    rating = strategy_rating(scores, own, quality)
    assert list(rating.contributions) == list(own.components)
    total = sum(rating.contributions.values()) + rating.quality_points
    assert total == pytest.approx(rating.rating)
    share = quality_share(own, quality)
    assert rating.rating == pytest.approx((1 - share) * rating.signs + share * (quality or 0))


@pytest.mark.parametrize(
    ("ratings", "best"),
    [
        ((60, 70, 65), "medium_term"),
        ((60, 60, 65), "long_term"),
        ((70, 70, 65), "short_term"),  # equal: the shorter
        ((20, 80.0000000001, 80), "medium_term"),
        ((20, 80, 80.0000000001), "medium_term"),  # equal apart from rounding errors
        ((50, 10, 10), "short_term"),
        ((49.9999999999, 10, 10), "short_term"),
        ((49.9, 49, 10), None),
        ((0, 0, 0), None),
        ((math.nan, math.nan, math.nan), None),
        ((math.nan, 60, 55), "medium_term"),
    ],
)
def test_the_best_strategy(ratings: tuple[float, float, float], best: str | None) -> None:
    assert best_strategy(dict(zip(Strategy, ratings, strict=True)), 50) == best


@pytest.mark.parametrize(
    ("rating", "color"),
    [
        (0, "hsl(0, 70%, 58%)"),
        (50, "hsl(60, 70%, 58%)"),
        (100, "hsl(120, 70%, 58%)"),
        (61.7, "hsl(74, 70%, 58%)"),
        (-5, "hsl(0, 70%, 58%)"),
        (130, "hsl(120, 70%, 58%)"),
        (None, None),
        (float("nan"), None),
    ],
)
def test_rating_color(settings: Settings, rating: float | None, color: str | None) -> None:
    assert rating_color(rating, settings.rating.color) == color


def test_every_component_of_the_settings_has_a_name(settings: Settings) -> None:
    names = {strategy: entry.name for strategy, entry in STRATEGIES.items()}
    assert list(names.values()) == ["Short-term", "Medium-term", "Long-term"]
    for strategy, entry in STRATEGIES.items():
        assert list(settings.strategies.of(strategy).components) == list(entry.components)


def test_names_of_ratings_and_orders() -> None:
    assert rating_name("long_term") == "Long-term"
    assert rating_name("best_entry") == "Best entry (retired on 2026-12-25)"
    with pytest.raises(KeyError):
        rating_name("best")
    assert list(ORDERS) == list(ListOrder)
    assert [order.strategy for order in ListOrder] == [None, *Strategy]


@pytest.mark.parametrize(
    ("base", "points", "final"),
    [(78.0, -10, 68.0), (59.7, 0, 59.7), (95.5, 15, 100.0), (4.0, -15, 0.0)],
)
def test_the_news_adjustment_stays_on_the_scale(base: float, points: int, final: float) -> None:
    assert adjusted_rating(base, points, -15, 15) == AdjustedRating(base, points, final)


@pytest.mark.parametrize("points", [-16, 16])
def test_an_adjustment_outside_its_limits_is_refused(points: int) -> None:
    with pytest.raises(ValueError, match="not between -15 and 15"):
        adjusted_rating(50.0, points, -15, 15)
