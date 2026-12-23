"""Forward returns and drops by hand."""

import numpy as np
import pandas as pd
import pytest

from stock_scanner.backtest.outcomes import NO_EXIT, exit_rows, forward_outcomes, universe_outcomes
from stock_scanner.prices.adjust import adjusted_bars
from tests.helpers import bars_from_closes


def outcomes(bars: pd.DataFrame, horizon: int, benchmark: pd.DataFrame | None = None) -> dict:
    index = bars if benchmark is None else benchmark
    return forward_outcomes(adjusted_bars(bars), adjusted_bars(index), horizon).to_dict("list")


def test_entry_at_the_next_open_and_exit_at_the_close() -> None:
    bars = bars_from_closes([100, 101, 105, 120, 90], lows={0: 1, 1: 95, 2: 72, 3: 110, 4: 60})
    bars["open"] = [99.0, 80.0, 100.0, 125.0, 100.0]
    result = outcomes(bars, 2)
    # Day 0: in at 80, out at 105; day 1: in at 100, out at 120; day 2: in at 125, out at 90.
    assert result["returns"][:3] == pytest.approx([105 / 80 - 1, 0.20, 90 / 125 - 1])
    # The lows of the case day and of the days after the exit do not count.
    assert result["drops"][:3] == pytest.approx([72 / 80 - 1, 72 / 100 - 1, 60 / 125 - 1])
    # Two sessions later there is no bar any more.
    assert np.isnan(result["returns"][3:]).all()
    assert np.isnan(result["drops"][3:]).all()


def test_drop_is_zero_if_the_price_never_was_below_the_entry() -> None:
    assert outcomes(bars_from_closes([50, 60, 61, 62]), 3)["drops"][0] == 0
    assert outcomes(bars_from_closes([50, 60, 70, 65], lows={2: 61, 3: 62}), 3)["drops"][0] == 0


def test_horizon_of_one_session() -> None:
    bars = bars_from_closes([10, 12]).assign(open=[10.0, 8.0], low=[10.0, 6.0])
    result = outcomes(bars, 1)
    assert (result["returns"][0], result["drops"][0]) == pytest.approx((0.5, -0.25))


def test_a_missing_session_is_not_counted() -> None:
    benchmark = bars_from_closes([100, 110, 120, 132, 150])
    bars = bars_from_closes([10, 10, 99, 15, 20]).drop(benchmark.index[2])
    result = outcomes(bars, 2, benchmark)
    # The second own bar after day 0 is that of day 3; the benchmark uses the same dates.
    assert result["returns"][0] == pytest.approx(0.5)
    assert result["benchmark_returns"][0] == pytest.approx(132 / 110 - 1)


def test_benchmark_without_a_bar_on_the_exit_date() -> None:
    bars = bars_from_closes([10, 10, 11, 12])
    result = outcomes(bars, 2, bars.drop(bars.index[2]))
    assert result["returns"][0] == pytest.approx(0.1)
    assert np.isnan(result["benchmark_returns"][0])


def test_dividend_inside_the_window() -> None:
    # A price of 100 pays 20 and trades at 80: nothing was gained or lost.
    bars = bars_from_closes([100, 100, 80, 80])
    bars["adj_close"] = [80.0, 80.0, 80.0, 80.0]
    result = outcomes(bars, 2)
    assert (result["returns"][0], result["drops"][0]) == pytest.approx((0, 0))


def test_universe_outcomes_align_tickers_by_date() -> None:
    long = adjusted_bars(bars_from_closes([10, 10, 11, 22]))
    short = adjusted_bars(bars_from_closes([5, 5, 10, 5])).iloc[1:]
    result = universe_outcomes({"L": long, "S": short}, long, long.index, 1)
    expected = [[0, np.nan], [0, 0], [0, 0], [np.nan, np.nan]]
    np.testing.assert_allclose(result.returns, expected)
    result = universe_outcomes({"L": long, "S": short}, long, long.index, 2)
    np.testing.assert_allclose(
        result.returns, [[0.1, np.nan], [1.0, -0.5], [np.nan] * 2, [np.nan] * 2]
    )
    np.testing.assert_allclose(result.benchmark_returns[1], [1.0, 1.0])


def test_exit_rows_belong_to_the_same_windows() -> None:
    long = adjusted_bars(bars_from_closes([10, 10, 11, 22, 30]))
    gap = long.drop(long.index[2])
    exits = exit_rows({"L": long, "G": gap}, long.index, 2)
    # The second own bar after day 0 is that of day 3 where day 2 is missing.
    none = NO_EXIT
    assert exits.tolist() == [[2, 3], [3, 4], [4, none], [none, none], [none, none]]
    outcomes = universe_outcomes({"L": long, "G": gap}, long, long.index, 2)
    assert (np.isfinite(outcomes.returns) == (exits != NO_EXIT)).all()
