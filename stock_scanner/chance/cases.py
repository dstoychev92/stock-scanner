"""The past stock-days that the chance of gain is fitted to and judged on.

They are the cases of the backtest's baseline: every day on which a stock passes the universe
filters. The outcome is that of the history log: the return from the close of the day to the
close a number of sessions of the exchange later, on prices adjusted for splits and dividends.
"""

from dataclasses import dataclass, fields

import numpy as np
import pandas as pd

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.backtest.cases import CaseSource
from stock_scanner.chance.features import feature_registry, feature_values
from stock_scanner.config import Settings
from stock_scanner.history.outcomes import close_return, is_gain


@dataclass(frozen=True)
class StockDays:
    """Every stock-day that counts, whether its outcome is known or not.

    Attributes:
        dates: The sessions up to the as-of date; the rows.
        features: The ids of the features, in the order of the columns of `values`.
        rows: The position in `dates` of each stock-day.
        columns: Which stock each is.
        values: The features, stock-days x features.
        closes: The adjusted closes, dates x stocks; NaN where a stock has no bar.
    """

    dates: pd.DatetimeIndex
    features: tuple[str, ...]
    rows: np.ndarray
    columns: np.ndarray
    values: np.ndarray
    closes: np.ndarray

    def cases(self, horizon: int) -> "ChanceCases":
        """Return the stock-days whose close `horizon` sessions later is known."""
        returns = forward_returns(self.closes, horizon)[self.rows, self.columns]
        known = np.isfinite(returns)
        return ChanceCases(
            self.values[known], returns[known], self.rows[known], self.columns[known]
        )


@dataclass(frozen=True)
class ChanceCases:
    """Cases of one horizon: aligned arrays, one entry per case. Returns are in percent."""

    values: np.ndarray
    returns: np.ndarray
    rows: np.ndarray
    columns: np.ndarray

    @property
    def gained(self) -> np.ndarray:
        """Whether each case was a gain."""
        return is_gain(self.returns)

    def where(self, wanted: np.ndarray) -> "ChanceCases":
        """Return the cases for which a boolean array is true."""
        return ChanceCases(*(getattr(self, field.name)[wanted] for field in fields(self)))


def stock_days(analysis: UniverseAnalysis, source: CaseSource, settings: Settings) -> StockDays:
    """Return the stock-days of an analysis up to its date.

    Args:
        analysis: The analysis of a preset.
        source: What the backtest makes its cases from (`case_source` of the same analysis).
        settings: Application settings, the same as those of the analysis.
    """
    rows, columns = np.nonzero(source.counted)
    closes = np.full(source.counted.shape, np.nan)
    for column, bars in enumerate(source.bars.values()):
        closes[source.dates.get_indexer(bars.index), column] = bars["close"].to_numpy()
    return StockDays(
        dates=source.dates,
        features=tuple(feature_registry(settings)),
        rows=rows,
        columns=columns,
        values=feature_values(analysis, source.conditions, rows, columns, settings),
        closes=closes,
    )


def forward_returns(closes: np.ndarray, horizon: int) -> np.ndarray:
    """Return the return from each close to that `horizon` rows later, in percent.

    Args:
        closes: Adjusted closes, dates x stocks, with a row for every session.
        horizon: Sessions to the end.

    Returns:
        An array like `closes`; NaN where one of the two closes is missing.
    """
    later = np.full(closes.shape, np.nan)
    later[:-horizon] = closes[horizon:]
    return close_return(closes, later)


def training_cases(cases: ChanceCases, horizon: int, step: int, before_row: int) -> ChanceCases:
    """Return the cases to fit on: thinned, and with nothing in them that was known too late.

    Args:
        cases: The cases.
        horizon: Their horizon.
        step: Only the days at every so many sessions count.
        before_row: The first date that is too late. The whole window of a case ends before it.
    """
    return cases.where((cases.rows % step == 0) & (cases.rows + horizon < before_row))
