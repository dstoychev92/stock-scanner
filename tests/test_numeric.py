import numpy as np
import pandas as pd

from stock_scanner.numeric import plain_value, weighted_average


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
