"""What followed breakouts from a long low base: a plain count of the past, outside the model.

Asked for by the user, who expects them to be good. A stock-day belongs to the pattern if the
breakout signal is active, no close of the base was above the breakout level, and the base lay low
in the long range. The base are the sessions before the day (`[chance.features] base_sessions`).
Beside it stand all stock-days and all breakouts, measured in the same way.
"""

from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.backtest.cases import CaseSource
from stock_scanner.chance.cases import ChanceCases, StockDays
from stock_scanner.config import Settings
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.signals.rules import previous_highest_close

BREAKOUT_SIGNAL = "B1"
POSITION_FEATURE = "base_position"


class DayGroup(StrEnum):
    """Which stock-days are counted."""

    ALL = "all"
    BREAKOUTS = "breakouts"
    BASE_BREAKOUTS = "base_breakouts"


@dataclass(frozen=True)
class FollowingReturns:
    """What followed some stock-days.

    Attributes:
        cases: Their number.
        stocks: Different stocks among them.
        sessions: Different days among them.
        gain_share: Share with a gain, a fraction; None without a case, like the rest.
        mean_return: Mean return in percent.
        median_return: The middle one.
        enough_cases: Whether they are as many as a figure of the backtest needs.
    """

    cases: int
    stocks: int
    sessions: int
    gain_share: float | None
    mean_return: float | None
    median_return: float | None
    enough_cases: bool


@dataclass(frozen=True)
class GroupReturns:
    """What followed the days of one group after one horizon, by year of the day and in all."""

    group: DayGroup
    horizon: int
    total: FollowingReturns
    years: dict[int, FollowingReturns]


def base_breakout_returns(
    analysis: UniverseAnalysis, source: CaseSource, days: StockDays, settings: Settings
) -> tuple[GroupReturns, ...]:
    """Count what followed the stock-days of every group, for every horizon of the chance.

    Args:
        analysis: The analysis of a preset.
        source: What the backtest makes its cases from.
        days: The stock-days of the same analysis.
        settings: Application settings, the same as those of the analysis.
    """
    members = {
        DayGroup.ALL: np.ones(source.counted.shape, dtype=bool),
        DayGroup.BREAKOUTS: _breakouts(analysis, source),
        DayGroup.BASE_BREAKOUTS: base_breakout_days(analysis, source, days, settings),
    }
    years = days.dates.year.to_numpy()
    result = []
    for horizon in settings.chance.horizons:
        cases = days.cases(horizon)
        for group, belongs in members.items():
            chosen = cases.where(belongs[cases.rows, cases.columns])
            year_of_case = years[chosen.rows]
            fewest = settings.backtest.min_cases
            result.append(
                GroupReturns(
                    group,
                    horizon,
                    _following(chosen, fewest),
                    {
                        year: _following(chosen.where(year_of_case == year), fewest)
                        for year in np.unique(years[cases.rows]).tolist()
                    },
                )
            )
    return tuple(result)


def base_breakout_days(
    analysis: UniverseAnalysis, source: CaseSource, days: StockDays, settings: Settings
) -> np.ndarray:
    """Return which stock-days are breakouts from a long low base, dates x stocks."""
    never_above = np.zeros(source.counted.shape, dtype=bool)
    for column, bars in enumerate(source.bars.values()):
        close = bars["close"]
        level = previous_highest_close(close, settings.signals.breakout.high_sessions)
        highest = previous_highest_close(close, settings.chance.features.base_sessions)
        rows = source.dates.get_indexer(bars.index)
        never_above[rows, column] = (highest <= level).to_numpy()
    low = np.zeros(source.counted.shape, dtype=bool)
    position = days.values[:, days.features.index(POSITION_FEATURE)]
    highest_position = settings.chance.base_breakout.max_base_position
    low[days.rows, days.columns] = without_rounding_errors(position) <= highest_position
    return _breakouts(analysis, source) & never_above & low


def _breakouts(analysis: UniverseAnalysis, source: CaseSource) -> np.ndarray:
    active = analysis.signals.active[BREAKOUT_SIGNAL].to_numpy()[: len(source.dates)]
    return active & source.counted


def _following(cases: ChanceCases, fewest: int) -> FollowingReturns:
    count = len(cases.returns)
    return FollowingReturns(
        cases=count,
        stocks=len(np.unique(cases.columns)),
        sessions=len(np.unique(cases.rows)),
        gain_share=float(cases.gained.mean()) if count else None,
        mean_return=float(cases.returns.mean()) if count else None,
        median_return=float(np.median(cases.returns)) if count else None,
        enough_cases=count >= fewest,
    )
