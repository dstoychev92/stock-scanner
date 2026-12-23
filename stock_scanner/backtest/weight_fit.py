"""The fixed procedures that derive the weights of a rating's parts from past cases.

Both look at the return of each case over the benchmark in the same window, and at the
scores of the parts on the day of the case. Neither knows which cases it is given: the
caller must pass only those of the fitting period.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations

import numpy as np

from stock_scanner.numeric import without_rounding_errors
from stock_scanner.rating import MAX_RATING


@dataclass(frozen=True)
class Fit:
    """What a procedure found.

    Attributes:
        values: Per part the figure that its weight comes from: the regression coefficient
            or the difference in returns. None if it cannot be computed. Fractions.
        weights: Per part the weight; they add up to one. None if no value is positive.
    """

    values: dict[str, float | None]
    weights: dict[str, float] | None


@dataclass(frozen=True)
class CrossProducts:
    """All that least squares with an intercept needs to know about some cases.

    Attributes:
        names: The parts, in the order of the arrays.
        parts: Sums of the products of each two parts, both minus their means.
        target: Sums of the products of each part and the target, both minus their means.
    """

    names: tuple[str, ...]
    parts: np.ndarray
    target: np.ndarray


def cross_products(names: Sequence[str], scores: np.ndarray, excess: np.ndarray) -> CrossProducts:
    """Return the cross-products of the cases for which the benchmark's return is known.

    Args:
        names: The parts of the rating.
        scores: Their scores, 0 to 100, cases x parts.
        excess: The return of each case over the benchmark; NaN if that is unknown.
    """
    known = np.isfinite(excess)
    # Without a case there is nothing to average, and every product is zero.
    if not known.any():
        return CrossProducts(tuple(names), np.zeros((len(names),) * 2), np.zeros(len(names)))
    shares, target = scores[known] / MAX_RATING, excess[known]
    shares = shares - shares.mean(axis=0)
    return CrossProducts(tuple(names), shares.T @ shares, shares.T @ (target - target.mean()))


def unconstrained_coefficients(products: CrossProducts) -> dict[str, float]:
    """Return the ordinary least squares coefficients, which may be negative."""
    solution = np.linalg.lstsq(products.parts, products.target, rcond=None)[0]
    return dict(zip(products.names, solution.tolist(), strict=True))


def regression_fit(products: CrossProducts) -> Fit:
    """Fit by least squares with an intercept and without negative coefficients.

    The best solution uses some of the parts, on which it is the ordinary least squares
    solution with only positive coefficients. So trying every subset finds it exactly.
    """
    count = len(products.names)
    best, largest_gain = np.zeros(count), 0.0
    for size in range(1, count + 1):
        for subset in map(list, combinations(range(count), size)):
            inner, target = products.parts[np.ix_(subset, subset)], products.target[subset]
            # Parts that depend on each other: a smaller subset explains as much.
            if np.linalg.matrix_rank(inner, hermitian=True) < size:
                continue
            solution = np.linalg.solve(inner, target)
            # By how much the sum of squared errors is smaller than with the mean alone.
            gain = float(solution @ target)
            if (without_rounding_errors(solution) > 0).all() and gain > largest_gain:
                best, largest_gain = np.zeros(count), gain
                best[subset] = solution
    return _fit(dict(zip(products.names, best.tolist(), strict=True)))


def evidence_fit(names: Sequence[str], scores: np.ndarray, excess: np.ndarray) -> Fit:
    """Compare per part the cases with a score above zero with those with a score of zero.

    The value is the difference between their mean returns over the benchmark; None if
    there are no cases of one of the two sorts.

    Args:
        names: The parts of the rating.
        scores: Their scores, 0 to 100, cases x parts.
        excess: The return of each case over the benchmark; NaN if that is unknown.
    """
    known = np.isfinite(excess)
    active, excess = scores[known] > 0, excess[known]
    values: dict[str, float | None] = {}
    for name, on in zip(names, active.T, strict=True):
        both = on.any() and not on.all()
        values[name] = float(excess[on].mean() - excess[~on].mean()) if both else None
    return _fit(values)


def _fit(values: dict[str, float | None]) -> Fit:
    """Turn the positive values into weights; negative and unknown ones count as zero."""
    positive = {
        name: value if value is not None and without_rounding_errors(value) > 0 else 0.0
        for name, value in values.items()
    }
    total = sum(positive.values())
    weights = {name: value / total for name, value in positive.items()} if total else None
    return Fit(values, weights)
