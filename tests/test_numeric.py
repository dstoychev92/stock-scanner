import numpy as np
import pandas as pd
import pytest

from stock_scanner.numeric import plain_value, rounded, weighted_average


def test_weighted_average_uses_the_ratio_of_the_weights() -> None:
    values = {"a": pd.Series([10.0, np.nan]), "b": pd.Series([40.0, 40.0])}
    result = weighted_average(values, {"a": 1.0, "b": 2.0, "unused": 9.0})
    assert result[0] == 30
    assert np.isnan(result[1])


def test_plain_value() -> None:
    assert [plain_value(value) for value in (np.nan, pd.NA, None)] == [None] * 3
    assert type(plain_value(np.float64(1.5))) is float
    assert type(plain_value(np.bool_(True))) is bool
    assert type(plain_value(np.int64(3))) is int


# The same values are in `web/src/lib/format.test.ts`.
@pytest.mark.parametrize(
    ("value", "whole", "one_decimal"),
    [
        (62.5, 63, 62.5),
        (81.25, 81, 81.3),
        (0.05, 0, 0.1),
        (62.49999999999999, 63, 62.5),
        (81.24999999999999, 81, 81.3),
        (62.49, 62, 62.5),
        (81.249, 81, 81.2),
        (-4.25, -4, -4.3),
        (-0.01, 0, 0),
    ],
)
def test_rounded_takes_halves_up(value: float, whole: float, one_decimal: float) -> None:
    assert rounded(value) == whole
    assert rounded(value, 1) == one_decimal
    assert "-0" not in f"{rounded(-0.01, 1):+.1f}"
