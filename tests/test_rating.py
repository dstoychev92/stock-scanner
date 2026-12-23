"""Group scores, both timing ratings, the buy rating and its colour, by hand."""

from collections.abc import Collection

import numpy as np
import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.rating import (
    ENTRY,
    VARIANTS,
    AdjustedRating,
    TimingVariant,
    adjusted_rating,
    best_entry_group,
    buy_rating,
    entry_score,
    group_scores,
    rating_color,
    timing_contributions,
    timing_ratings,
)
from stock_scanner.signals.definitions import SIGNALS, SignalGroup
from tests.helpers import tune

DATES = pd.DatetimeIndex(["2024-06-14"], name="date")
ALL, BEST = TimingVariant.ALL_GROUPS, TimingVariant.BEST_ENTRY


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


def ratings_of(settings: Settings, *signals: str) -> tuple[float, float]:
    """Return "all groups" and "best entry" of a stock with these active signals."""
    groups = group_scores(active_signals({"A": signals}))
    ratings = timing_ratings(groups, one_day({"A": True}), settings.rating.group_weights)
    return ratings[ALL]["A"].iloc[0], ratings[BEST]["A"].iloc[0]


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


def test_timing_ratings_by_hand(settings: Settings) -> None:
    # Trend 50, pullback 100, volume 100, relative strength 100, the others 0.
    signals = ["T1", "T4", "P1", "P2", "V1", "V2", "R1"]
    all_groups, best_entry = ratings_of(settings, *signals)
    assert all_groups == pytest.approx((50 + 0 + 100 + 0 + 100 + 100) / 6)  # 58.3
    assert best_entry == pytest.approx((50 + 100 + 100 + 100) / 4)  # 87.5


@pytest.mark.parametrize(
    ("signals", "entry"),
    [
        (["B1", "B2", "P1", "M1"], 200 / 3),  # breakout is the highest
        (["B1", "P1", "P2", "M1", "M2"], 100),  # pullback
        (["B1", "P1", "M1", "M2", "M3"], 100),  # momentum
        ([], 0),
    ],
)
def test_the_best_of_the_three_entry_groups_counts(
    settings: Settings, signals: list[str], entry: float
) -> None:
    groups = group_scores(active_signals({"A": signals}))
    assert entry_score(groups)["A"].iloc[0] == pytest.approx(entry)
    # Trend, volume and relative strength are 0.
    assert ratings_of(settings, *signals)[1] == pytest.approx(entry / 4)


def test_changed_group_weights(settings: Settings) -> None:
    changed = tune(settings, "rating.group_weights", trend=3.0, pullback=2.0, entry=4.0)
    # Trend 100, pullback 50, the others 0.
    all_groups, best_entry = ratings_of(changed, "T1", "T2", "T3", "T4", "P1")
    assert all_groups == pytest.approx((3 * 100 + 2 * 50) / (3 + 1 + 2 + 1 + 1 + 1))
    assert best_entry == pytest.approx((3 * 100 + 4 * 50) / (3 + 4 + 1 + 1))


def contributions_of(settings: Settings, *signals: str) -> tuple[dict[str, float], ...]:
    """Return the parts of "all groups" and "best entry"; checks that they add up."""
    groups = group_scores(active_signals({"A": signals}))
    parts = {
        variant: {name: points["A"].iloc[0] for name, points in by_name.items()}
        for variant, by_name in timing_contributions(groups, settings.rating.group_weights).items()
    }
    ratings = ratings_of(settings, *signals)
    assert (sum(parts[ALL].values()), sum(parts[BEST].values())) == pytest.approx(ratings)
    return parts[ALL], parts[BEST]


def test_contributions_by_hand(settings: Settings) -> None:
    # Trend 50, breakout 33.3, pullback 100, momentum 66.7, volume 50, relative strength 100.
    signals = ["T1", "T4", "B2", "P1", "P2", "M1", "M3", "V1", "R1"]
    all_groups, best_entry = contributions_of(settings, *signals)
    assert all_groups == pytest.approx(
        {
            "trend": 50 / 6,
            "breakout": 100 / 18,
            "pullback": 100 / 6,
            "momentum": 100 / 9,
            "volume": 50 / 6,
            "relative_strength": 100 / 6,
        }
    )
    assert best_entry == pytest.approx(
        {"trend": 12.5, "entry": 25, "volume": 12.5, "relative_strength": 25}
    )
    assert list(all_groups) == [str(group) for group in SignalGroup]
    assert list(best_entry) == ["trend", ENTRY, "volume", "relative_strength"]


def test_contributions_with_changed_weights(settings: Settings) -> None:
    changed = tune(settings, "rating.group_weights", trend=3.0, pullback=2.0, entry=4.0, volume=0.0)
    # Trend 100, pullback 50, volume 100 (without weight), the others 0.
    signals = ["T1", "T2", "T3", "T4", "P1", "V1", "V2"]
    all_groups, best_entry = contributions_of(changed, *signals)
    nothing = {"volume": 0, "relative_strength": 0}
    assert all_groups == pytest.approx(
        {"trend": 300 / 8, "breakout": 0, "pullback": 100 / 8, "momentum": 0, **nothing}
    )
    assert best_entry == pytest.approx({"trend": 300 / 8, "entry": 200 / 8, **nothing})


@pytest.mark.parametrize(
    ("signals", "best"),
    [
        (["B1", "B2", "P1", "M1"], "breakout"),  # 66.7, 50, 33.3
        (["B1", "P1", "M1"], "pullback"),  # 33.3, 50, 33.3
        (["B1", "P1", "M1", "M2"], "momentum"),  # 33.3, 50, 66.7
        (["B1", "M1"], "breakout"),  # equal: the first in the order counts
        (["P1", "P2", "M1", "M2", "M3"], "pullback"),
        (["B1", "B2", "B3", "P1", "P2"], "breakout"),
        ([], "breakout"),
    ],
)
def test_which_entry_group_counts(signals: list[str], best: str) -> None:
    groups = group_scores(active_signals({"A": signals, "B": ["M1"]}))
    assert best_entry_group(groups).iloc[0].to_dict() == {"A": best, "B": "momentum"}


def test_not_eligible_has_no_rating(settings: Settings) -> None:
    groups = group_scores(active_signals({"IN": [], "OUT": list(SIGNALS)}))
    eligible = one_day({"IN": True, "OUT": False})
    for timing in timing_ratings(groups, eligible, settings.rating.group_weights).values():
        assert timing["IN"].iloc[0] == 0
        assert np.isnan(timing["OUT"].iloc[0])
        buy = buy_rating(timing, settings.rating)
        assert np.isnan(buy.rating["OUT"].iloc[0])
        assert buy.timing_only.iloc[0].to_dict() == {"IN": True, "OUT": False}


def test_buy_rating_without_quality_is_the_timing_rating(settings: Settings) -> None:
    timing = one_day({"A": 70.0})
    buy = buy_rating(timing, settings.rating)
    pd.testing.assert_frame_equal(buy.rating, timing)
    assert buy.timing_only["A"].iloc[0]


def test_buy_rating_with_quality_for_some_stocks(settings: Settings) -> None:
    timing = one_day({"A": 70.0, "B": 70.0, "C": 70.0, "OUT": np.nan})
    quality = one_day({"OUT": 90.0, "B": np.nan, "A": 20.0})  # C is not in it at all
    buy = buy_rating(timing, settings.rating, quality)
    assert buy.rating.iloc[0, :3].to_list() == pytest.approx([0.6 * 70 + 0.4 * 20, 70, 70])
    assert np.isnan(buy.rating["OUT"].iloc[0])
    assert buy.timing_only.iloc[0].to_list() == [False, True, True, False]


def test_changed_rating_weights(settings: Settings) -> None:
    changed = tune(settings, "rating", timing_weight=1.0, quality_weight=3.0)
    buy = buy_rating(one_day({"A": 80.0}), changed.rating, one_day({"A": 40.0}))
    assert buy.rating["A"].iloc[0] == 50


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


def test_both_variants_are_described() -> None:
    assert [VARIANTS[variant].name for variant in TimingVariant] == ["All groups", "Best entry"]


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
