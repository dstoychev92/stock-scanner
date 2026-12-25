"""The scorecard: fits the chance of gain at one horizon, and states it.

Every feature is cut into a few ranges, and a missing value is a range of its own. Each range has a
weight, and the chance is the logistic function of the sum of the weights: a logistic regression
on the ranges, with a ridge penalty. Nothing here is random, so the same cases give the same
weights.

`fit_scorecard` is the only function that knows how the weights are found. Another method can take
its place as long as it returns a `Scorecard`.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

# The weights are final when a step of the fit changes none by more than this.
_TOLERANCE = 1e-10
_MAX_STEPS = 50
# Cases that are handled at once; it only limits the memory.
_CHUNK = 50_000
# A flag is 0 or 1, so this is the border between its two ranges.
_FLAG_EDGES = (0.5,)


class ChanceError(Exception):
    """The chance of gain cannot be estimated. The message says why, without a full stop."""


@dataclass(frozen=True)
class FeatureWeights:
    """The ranges of one feature and their weights.

    Attributes:
        feature: Its id.
        edges: The borders between the ranges, increasing. A value on a border belongs to the
            range below it.
        weights: In log-odds: that of a missing value, then those of the ranges from the lowest on.
            Over the cases of the fit they average zero.
    """

    feature: str
    edges: tuple[float, ...]
    weights: tuple[float, ...]


@dataclass(frozen=True)
class Scorecard:
    """The fitted model of one horizon.

    Attributes:
        horizon: Sessions to the end.
        base: The share of gains among the cases of the fit, a fraction: the normal chance.
        intercept: The log-odds of a stock whose weights add up to zero.
        features: The weights, one entry per feature.
        cases: Number of cases of the fit.
        penalty: The ridge penalty per case that was used.
    """

    horizon: int
    base: float
    intercept: float
    features: tuple[FeatureWeights, ...]
    cases: int
    penalty: float


def ridge_penalty(
    sessions: int, horizon: int, independent_stocks: float, typical_effect: float
) -> float:
    """Return the penalty per case for cases that depend on each other.

    The windows of a horizon that do not overlap, times the number of stocks that a day is worth,
    are taken as the number of independent cases. The prior belief that a weight is about as large
    as `typical_effect` is worth `1 / typical_effect ** 2` in the units of one independent case.

    Args:
        sessions: Sessions that the cases are spread over.
        horizon: Sessions per window.
        independent_stocks: Independent cases per window.
        typical_effect: The expected size of a weight, in log-odds.
    """
    independent = sessions / horizon * independent_stocks
    return 1 / (typical_effect**2 * independent)


def range_edges(values: np.ndarray, ranges: int, *, is_flag: bool) -> tuple[float, ...]:
    """Return the borders that cut the known values into ranges with equally many cases.

    There are fewer ranges if many values are equal. Equal values are never torn apart.
    """
    if is_flag:
        return _FLAG_EDGES
    known = values[np.isfinite(values)].astype(float)
    if not len(known):
        return ()
    edges = np.quantile(known, np.arange(1, ranges) / ranges)
    # Nothing lies above the highest value. If many cases have it, they are a range of their own.
    highest = known.max()
    lower = known[known < highest]
    if not len(lower):
        return ()
    return tuple(np.unique(np.where(edges == highest, lower.max(), edges)).tolist())


def range_numbers(values: np.ndarray, edges: Sequence[float]) -> np.ndarray:
    """Return the range of each value: 0 for a missing one, 1 for the lowest range and so on."""
    values = values.astype(float)
    numbers = np.searchsorted(np.asarray(edges, dtype=float), values, side="left") + 1
    return np.where(np.isfinite(values), numbers, 0)


def fit_scorecard(
    names: Sequence[str],
    flags: Sequence[bool],
    values: np.ndarray,
    gained: np.ndarray,
    horizon: int,
    ranges: int,
    penalty: float,
) -> Scorecard:
    """Fit the scorecard of one horizon.

    Args:
        names: The ids of the features.
        flags: Per feature whether it is 0 or 1.
        values: The features of the cases, cases x features.
        gained: Boolean, whether each case was a gain.
        horizon: The horizon of the cases.
        ranges: Ranges per feature that is no flag.
        penalty: The ridge penalty per case. With 0 the weights are the most likely ones.

    Raises:
        ChanceError: If there are not both gains and losses.
    """
    base = float(gained.mean()) if len(gained) else 0.0
    if not 0 < base < 1:
        raise ChanceError(f"the past cases of {horizon} sessions are not both gains and losses")
    edges = [
        range_edges(values[:, column], ranges, is_flag=is_flag)
        for column, is_flag in enumerate(flags)
    ]
    sizes = [len(entry) + 2 for entry in edges]
    starts = np.concatenate([[0], np.cumsum(sizes)])
    # The column of the design matrix, after the intercept, that is 1 for each case and feature.
    places = np.column_stack(
        [
            range_numbers(values[:, column], entry) + starts[column] + 1
            for column, entry in enumerate(edges)
        ]
    ).astype(np.int32)
    solution = _logistic_ridge(places, gained.astype(float), int(starts[-1]) + 1, base, penalty)

    counts = np.bincount(places.ravel(), minlength=len(solution))[1:]
    intercept, weights = float(solution[0]), solution[1:]
    features = []
    for column, name in enumerate(names):
        chosen = slice(starts[column], starts[column + 1])
        # A constant can move between the intercept and a feature. This makes zero mean "usual".
        usual = float(counts[chosen] @ weights[chosen]) / len(gained)
        intercept += usual
        centred = np.where(counts[chosen] > 0, weights[chosen] - usual, 0.0)
        features.append(FeatureWeights(name, edges[column], tuple(centred.tolist())))
    return Scorecard(horizon, base, intercept, tuple(features), len(gained), penalty)


def _logistic_ridge(
    places: np.ndarray, target: np.ndarray, size: int, base: float, penalty: float
) -> np.ndarray:
    """Return the intercept and the weights that minimise the mean log loss and the penalty.

    Newton's method: the problem is convex, so there is one minimum.
    """
    solution = np.zeros(size)
    solution[0] = np.log(base / (1 - base))
    ridge = np.full(size, penalty)
    ridge[0] = 0.0
    for _ in range(_MAX_STEPS):
        gradient, curvature = -ridge * solution, np.diag(ridge)
        for start in range(0, len(target), _CHUNK):
            part = places[start : start + _CHUNK]
            design = np.zeros((len(part), size))
            design[:, 0] = 1.0
            design[np.arange(len(part))[:, None], part] = 1.0
            stated = _logistic(design @ solution)
            gradient += design.T @ (target[start : start + _CHUNK] - stated) / len(target)
            curvature += (design.T * (stated * (1 - stated))) @ design / len(target)
        # The ranges of a feature add up to the intercept, so without a penalty many solutions
        # are equally good. Least squares takes the smallest.
        step = np.linalg.lstsq(curvature, gradient, rcond=None)[0]
        solution += step
        if np.abs(step).max() < _TOLERANCE:
            break
    return solution


def _logistic(log_odds: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-log_odds))


def feature_log_odds(scorecard: Scorecard, values: np.ndarray) -> np.ndarray:
    """Return the weight that each feature of each case gets, cases x features."""
    return np.column_stack(
        [
            np.asarray(entry.weights)[range_numbers(values[:, column], entry.edges)]
            for column, entry in enumerate(scorecard.features)
        ]
    )


def stated_chances(scorecard: Scorecard, values: np.ndarray) -> np.ndarray:
    """Return the chance of a gain of each case, as a fraction.

    Args:
        scorecard: The model.
        values: The features, cases x features, in the order of the scorecard.
    """
    total = np.full(len(values), scorecard.intercept)
    for column, entry in enumerate(scorecard.features):
        total += np.asarray(entry.weights)[range_numbers(values[:, column], entry.edges)]
    return _logistic(total)


def start_chance(scorecard: Scorecard) -> float:
    """Return the chance of a stock whose weights add up to zero, as a fraction."""
    return float(_logistic(np.float64(scorecard.intercept)))


def points_of(scorecard: Scorecard, values: np.ndarray) -> np.ndarray:
    """Return what each feature adds to the chance of one stock, in points of chance.

    Weights add up in log-odds and not in points. So the whole distance between the chance and
    `start_chance` is shared out in proportion to the weights. The points then add up to it
    exactly, and each has the sign of its weight.

    Args:
        scorecard: The model.
        values: The features of the stock.
    """
    weights = feature_log_odds(scorecard, values[None, :])[0]
    start, total = start_chance(scorecard), float(weights.sum())
    chance = float(_logistic(np.float64(scorecard.intercept + total)))
    # Weights that cancel out leave no distance to share out: the slope at the start is the limit.
    per_unit = start * (1 - start) if abs(total) < _TOLERANCE else (chance - start) / total
    return 100 * per_unit * weights
