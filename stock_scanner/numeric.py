"""Small numeric helpers shared by the ratings, the market conditions and the scan."""

from collections.abc import Mapping
from typing import TypeVar

import numpy as np
import pandas as pd

Values = TypeVar("Values", pd.Series, pd.DataFrame)


def weighted_average(values: Mapping[str, Values], weights: Mapping[str, float]) -> Values:
    """Return the weighted average of aligned series or frames; NaN where any is NaN.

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
