"""The chance of gain of single stocks: from a fitted model to what is shown and stored.

Chances are stated in percent with one decimal. Everything that follows from a chance, such as its
distance from normal, the time span, the rank and the colour, comes from the stated number, so
that the numbers on a screen always fit together.
"""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from stock_scanner.analysis import PriceAnalysis
from stock_scanner.chance.features import feature_registry, feature_values
from stock_scanner.chance.fit import ChanceModel
from stock_scanner.chance.horizons import TimeSpan
from stock_scanner.chance.model import points_of, start_chance, stated_chances
from stock_scanner.config import ChanceColorSettings, ChanceSettings, RatingColorSettings, Settings
from stock_scanner.numeric import plain_value, rounded
from stock_scanner.rating import MAX_RATING, rating_color

DECIMALS = 1


@dataclass(frozen=True)
class HorizonChance:
    """The chance of a gain at one horizon.

    Attributes:
        horizon: Sessions to the end.
        chance: The chance in percent.
        base: The normal chance: the share of gains among all past cases, in percent.
        edge: The chance minus the normal one, in points.
        confirmed: Whether the horizon passed the check on later years.
    """

    horizon: int
    chance: float
    base: float
    edge: float
    confirmed: bool


@dataclass(frozen=True)
class StockChance:
    """The rating "chance of gain" of a stock on a scan date.

    Attributes:
        model_id: The stored model that it comes from.
        value: The rating: the chance at `horizon`, in percent.
        horizon: The horizon of the time span; the default one if there is none.
        span: The horizon at which the chance is furthest above normal; None if it stands out
            at none.
        horizons: The chances at every horizon, the shortest first.
        values: The features that they come from, by id; None where one is unknown.
    """

    model_id: int
    value: float
    horizon: int
    span: TimeSpan | None
    horizons: tuple[HorizonChance, ...]
    values: dict[str, float | None]


@dataclass(frozen=True)
class DayFeatures:
    """The features of the rated stocks of an analysis on its date, stocks x features."""

    tickers: tuple[str, ...]
    names: tuple[str, ...]
    values: np.ndarray


@dataclass(frozen=True)
class Contribution:
    """What one feature does to the chance of a stock.

    Attributes:
        feature: Its id.
        value: Its value; None if it is unknown.
        lower: The range that the value lies in goes from above this; None without a limit.
        upper: And up to this.
        points: What it adds to the chance, in points; negative if it lowers it.
    """

    feature: str
    value: float | None
    lower: float | None
    upper: float | None
    points: float


@dataclass(frozen=True)
class ChanceReasons:
    """What the chance of a stock at one horizon is made of.

    Attributes:
        horizon: The horizon.
        start: The chance of a stock whose values have no effect together, in percent.
        contributions: One per feature, the largest effect first. `start` and their points add
            up to the chance before it is rounded.
    """

    horizon: int
    start: float
    contributions: tuple[Contribution, ...]


def day_features(analysis: PriceAnalysis, market: pd.Series, settings: Settings) -> DayFeatures:
    """Return the features of every rated stock on the date of an analysis.

    Args:
        analysis: The analysis of a preset or of one stock.
        market: The market conditions number by date.
        settings: Application settings, the same as those of the analysis.
    """
    eligible = analysis.signals.eligible
    row = eligible.index.get_loc(pd.Timestamp(analysis.as_of))
    columns = np.flatnonzero(eligible.iloc[row].to_numpy())
    return DayFeatures(
        tickers=tuple(eligible.columns[columns]),
        names=tuple(feature_registry(settings)),
        values=feature_values(analysis, market, np.full(len(columns), row), columns, settings),
    )


def rate_chances(
    features: DayFeatures, model: ChanceModel, settings: ChanceSettings
) -> dict[str, StockChance]:
    """Return the chance of gain of every stock, by ticker.

    Args:
        features: The features of the stocks.
        model: A stored model that is usable with the settings (`is_usable`).
        settings: The settings of the chance of gain.
    """
    if not features.tickers:
        return {}
    chances = [stated_chances(card, features.values) for card in model.scorecards]
    result = {}
    for position, ticker in enumerate(features.tickers):
        horizons = tuple(
            _horizon_chance(card.horizon, stated[position], card.base, model)
            for card, stated in zip(model.scorecards, chances, strict=True)
        )
        span = time_span(horizons, settings.min_edge_points)
        shown = settings.default_horizon if span is None else dict(_by_span(horizons))[span].horizon
        values = zip(features.names, features.values[position], strict=True)
        result[ticker] = StockChance(
            model_id=_stored_id(model),
            value=next(entry.chance for entry in horizons if entry.horizon == shown),
            horizon=shown,
            span=span,
            horizons=horizons,
            values={name: plain_value(value) for name, value in values},
        )
    return result


def time_span(horizons: tuple[HorizonChance, ...], min_edge: float) -> TimeSpan | None:
    """Return the span at which a chance is furthest above normal; None if it is so at none.

    Of equal distances the shorter span counts: it is the one that has been tested more often.
    Horizons that the check does not confirm take part, and the result carries their mark.

    Args:
        horizons: The chances at every horizon, the shortest first.
        min_edge: The points above normal that are needed.
    """
    span, best = max(_by_span(horizons), key=lambda entry: entry[1].edge)
    return span if best.edge >= min_edge else None


def chance_reasons(model: ChanceModel, chance: StockChance) -> tuple[ChanceReasons, ...]:
    """Return what the chances of a stock are made of, for every horizon.

    Args:
        model: The model that they come from.
        chance: The stored chance of the stock.
    """
    result = []
    for card in model.scorecards:
        known = [chance.values.get(entry.feature) for entry in card.features]
        values = np.array([np.nan if value is None else value for value in known], dtype=np.float32)
        points = points_of(card, values)
        contributions = [
            Contribution(entry.feature, value, *_range_around(value, entry.edges), float(added))
            for entry, value, added in zip(card.features, known, points, strict=True)
        ]
        contributions.sort(key=lambda entry: -abs(entry.points))
        result.append(ChanceReasons(card.horizon, 100 * start_chance(card), tuple(contributions)))
    return tuple(result)


def chance_color(chance: float, ends: ChanceColorSettings, colors: RatingColorSettings) -> str:
    """Return the CSS colour of a chance on its own scale from red to green."""
    return rating_color(MAX_RATING * (chance - ends.red) / (ends.green - ends.red), colors) or ""


def _horizon_chance(horizon: int, stated: float, base: float, model: ChanceModel) -> HorizonChance:
    chance, normal = rounded(100 * stated, DECIMALS), rounded(100 * base, DECIMALS)
    edge = rounded(chance - normal, DECIMALS)
    return HorizonChance(horizon, chance, normal, edge, model.check(horizon).confirmed)


def _by_span(horizons: tuple[HorizonChance, ...]) -> list[tuple[TimeSpan, HorizonChance]]:
    return list(zip(TimeSpan, horizons, strict=True))


def _range_around(
    value: float | None, edges: tuple[float, ...]
) -> tuple[float | None, float | None]:
    if value is None:
        return None, None
    below = [edge for edge in edges if edge < value]
    above = [edge for edge in edges if edge >= value]
    return (below[-1] if below else None), (above[0] if above else None)


def _stored_id(model: ChanceModel) -> int:
    if model.id is None:
        raise ValueError("only a stored model can rate stocks: the ratings name its id")
    return model.id


def chances_by_span(chance: StockChance) -> Mapping[TimeSpan, HorizonChance]:
    """Return the chances of a stock by time span."""
    return dict(_by_span(chance.horizons))
