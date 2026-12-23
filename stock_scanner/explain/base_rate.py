"""The base rate of an outlook: how often past cases like today's ended higher."""

from dataclasses import dataclass

from stock_scanner.backtest.result import BacktestResult, Regime, Statistic
from stock_scanner.backtest.subjects import BASELINE, Subject
from stock_scanner.backtest.texts import subject_name
from stock_scanner.explain.schema import Direction
from stock_scanner.numeric import rounded

_DECIMALS = 1


@dataclass(frozen=True)
class BaseRate:
    """The share of past cases that ended higher after a number of sessions.

    Attributes:
        horizon: Sessions from the day of the case to its end.
        above_percent: Share of the cases with a gain, 0 to 100, as it is shown.
        cases: Number of cases.
        past_days: Which past stock-days are counted, in words.
        fallback: Whether these are all stock-days, because there are too few with the same
            active signal groups.
    """

    horizon: int
    above_percent: float
    cases: int
    past_days: str
    fallback: bool

    def percent(self, direction: Direction) -> float:
        """Return how often the past cases went in a direction, 0 to 100."""
        if direction == Direction.ABOVE:
            return self.above_percent
        return rounded(100 - self.above_percent, _DECIMALS)


def base_rate(backtest: BacktestResult, groups: Subject, horizon: int) -> BaseRate | None:
    """Return the base rate of a stock for one horizon, over days in every market.

    Args:
        backtest: The statistics of past cases.
        groups: The stock's combination of active signal groups.
        horizon: Sessions from the day of the case to its end.

    Returns:
        The rate of the combination, else that of all stock-days; None if even they have too
        few cases.
    """
    for subject in (groups, BASELINE):
        statistic = backtest.statistic(subject, horizon, Regime.ALL)
        if statistic is not None and statistic.enough_cases:
            return _to_rate(statistic, backtest, fallback=subject == BASELINE)
    return None


def _to_rate(statistic: Statistic, backtest: BacktestResult, *, fallback: bool) -> BaseRate:
    return BaseRate(
        horizon=statistic.horizon,
        above_percent=rounded(100 * statistic.summary.positive_share, _DECIMALS),
        cases=statistic.summary.cases,
        past_days=subject_name(statistic.subject, backtest.definition),
        fallback=fallback,
    )
