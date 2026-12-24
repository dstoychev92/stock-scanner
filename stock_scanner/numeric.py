"""Small numeric helpers shared by the ratings, the market conditions and the scan."""

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import TypeVar

import numpy as np
import pandas as pd

Values = TypeVar("Values", pd.Series, pd.DataFrame, float)

# Beyond this, decimals are only errors of binary arithmetic: 62.49999999999999 is 62.5.
_EXACT_DECIMALS = 9


def relative_change(start: float, end: float) -> float:
    """Return the change from one price to a later one as a fraction: 0.05 for 5% higher."""
    return end / start - 1


def weighted_average(values: Mapping[str, Values], weights: Mapping[str, float]) -> Values:
    """Return the weighted average of numbers, aligned series or frames; NaN where any is NaN.

    Args:
        values: What to average, by name. Must not be empty.
        weights: A weight for at least every name in `values`. Only their ratio matters.
    """
    total = sum(weights[name] for name in values)
    return sum(weights[name] * value for name, value in values.items()) / total


def weighted_parts(values: Mapping[str, Values], weights: Mapping[str, float]) -> dict[str, Values]:
    """Return what each value adds to `weighted_average` of the same arguments.

    The parts add up to the average, apart from rounding errors.
    """
    total = sum(weights[name] for name in values)
    return {name: weights[name] * value / total for name, value in values.items()}


def plain_value(value: object) -> object:
    """Return a cell of a frame as a plain Python value, and a missing one as None."""
    if pd.isna(value):
        return None
    return value.item() if isinstance(value, np.generic) else value


def without_rounding_errors(values: np.ndarray) -> np.ndarray:
    """Return values as they would be without the errors of binary arithmetic.

    Use it before comparing a computed value with a limit that it can hit exactly.
    """
    return np.round(values, _EXACT_DECIMALS)


def rounded(value: float, decimals: int = 0) -> float:
    """Round a number for display: halves go up, for negative numbers down (away from zero).

    Every number that is shown rounds this way, in the web app in `web/src/lib/format.ts`.
    The built-in `round` and format strings take halves to the even digit instead.
    """
    exact = Decimal(repr(round(float(value), _EXACT_DECIMALS)))
    # Adding zero turns -0.0 into 0.0.
    return float(exact.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)) + 0.0
