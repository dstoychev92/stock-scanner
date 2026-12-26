"""How a part of a strategy did: what followed where it was on, and where it was off.

Pure functions. A part is a component of a strategy (`[strategies.*.components]`), and it is on if
its score is at least `[learning] part_on_score`. It is judged at the first check horizon of the
strategy. The same definition is measured twice: on the stocks in the history log with a known
outcome ("live"), and on all past stock-days of the backtest. Returns are in percent. A live one
runs from the close of the scan date, as every logged outcome does, one of the backtest from the
open of the next session, as every case there does.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from math import inf, sqrt
from statistics import fmean, stdev

import numpy as np
import pandas as pd

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.backtest.cases import case_source
from stock_scanner.backtest.stats import Summary, summarise
from stock_scanner.config import LearningSettings, Settings
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome, is_gain
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.rating import component_scores
from stock_scanner.signals.definitions import SIGNALS
from stock_scanner.strategies import Strategy
from stock_scanner.track_record.cases import known_returns

# Whether something was on in an entry; None if that is not known.
IsOn = Callable[[LogEntry], bool | None]


@dataclass(frozen=True)
class SideFigures:
    """What followed on one side, on or off.

    Attributes:
        cases: Number of cases.
        mean_return_percent: Their mean return; None without a case, like the next.
        gain_share: Share of them with a return above zero, as a fraction.
    """

    cases: int
    mean_return_percent: float | None
    gain_share: float | None


@dataclass(frozen=True)
class PartFigures:
    """What followed where a part was on, and where it was off."""

    on: SideFigures
    off: SideFigures

    @property
    def fewest_cases(self) -> int:
        """The number of cases on the side that has fewer."""
        return min(self.on.cases, self.off.cases)

    @property
    def difference(self) -> float | None:
        """The mean return where it was on less that where it was off, in percentage points."""
        if self.on.mean_return_percent is None or self.off.mean_return_percent is None:
            return None
        return self.on.mean_return_percent - self.off.mean_return_percent

    @property
    def sign(self) -> int:
        """1 if the difference is above zero, -1 if below, 0 if it is zero or unknown."""
        return _sign(self.difference)


@dataclass(frozen=True)
class DateDifferences:
    """The live difference as it is judged: measured per scan date.

    The stocks of one scan date share the move of the market, so every date is one observation. Its
    difference is the mean return where a part was on less that where it was off. Only dates with
    cases on both sides have one, and each counts the same.

    Attributes:
        dates: Number of these dates.
        mean: The mean of their differences, in percentage points; None without a date.
        deviation: Their sample standard deviation; None with fewer than two dates.
    """

    dates: int = 0
    mean: float | None = None
    deviation: float | None = None

    @property
    def sign(self) -> int:
        """1 if the mean is above zero, -1 if below, 0 if it is zero or unknown."""
        return _sign(self.mean)

    @property
    def standard_error(self) -> float | None:
        """The uncertainty of the mean, in percentage points; None if it is not known.

        It takes the dates as independent. The outcomes of nearby dates cover mostly the same
        sessions, so the real uncertainty is larger.
        """
        return None if self.deviation is None else self.deviation / sqrt(self.dates)

    @property
    def clearness(self) -> float | None:
        """The size of the mean as a multiple of its standard error; None if not known.

        Without any uncertainty every difference is infinitely clear, and no difference is not
        clear at all.
        """
        error = self.standard_error
        if error is None or self.mean is None:
            return None
        if not self.sign:
            return 0.0
        return abs(self.mean) / error if error else inf

    def is_clear(self, settings: LearningSettings) -> bool | None:
        """Return whether the difference is clear; None with too few dates to say so."""
        clearness = self.clearness
        if clearness is None or self.dates < settings.min_dates:
            return None
        return bool(without_rounding_errors(clearness) >= settings.min_clear)


@dataclass(frozen=True)
class LiveFigures(PartFigures):
    """What followed the logged stocks: all cases together, and the differences per scan date.

    The rule for a proposal goes by `by_date`. The figures of all cases are for display, and their
    number for the limit of cases.
    """

    by_date: DateDifferences = DateDifferences()


@dataclass(frozen=True)
class YearFigures:
    """The figures of the case days of one calendar year."""

    year: int
    figures: PartFigures


@dataclass(frozen=True)
class PartHistory:
    """What the backtest says about a part: over everything, and per calendar year."""

    overall: PartFigures
    years: tuple[YearFigures, ...]


@dataclass(frozen=True)
class BacktestParts:
    """What the backtest says about every part, by strategy and part.

    `as_of` is the date of the analysis behind it.
    """

    as_of: date
    parts: dict[Strategy, dict[str, PartHistory]]


def part_horizon(strategy: Strategy, settings: Settings) -> int:
    """Return the horizon at which the parts of a strategy are judged, in sessions."""
    return settings.strategies.of(strategy).check_horizons[0]


# On past prices


def backtest_parts(analysis: UniverseAnalysis, settings: Settings) -> BacktestParts:
    """Measure every part of every strategy on the cases of an analysis.

    The cases, their returns and their number are those of the backtest (`backtest/cases.py`).

    Args:
        analysis: The analysis of a preset.
        settings: Application settings, the same as those of the analysis.
    """
    source = case_source(analysis, settings)
    active = {name: frame.loc[source.dates] for name, frame in analysis.signals.active.items()}
    years = source.dates.year.to_numpy()
    parts = {}
    for strategy in Strategy:
        cases = source.stock_cases(part_horizon(strategy, settings))
        case_years, year_of = np.unique(years[cases.rows], return_inverse=True)
        parts[strategy] = {}
        for name, scores in component_scores(active, settings.strategies.of(strategy)).items():
            on = (scores.to_numpy() >= settings.learning.part_on_score)[cases.rows, cases.columns]
            # Two labels per year: off, then on.
            by_year = summarise(cases, 2 * year_of + on, 2 * len(case_years))
            off_overall, on_overall = summarise(cases, on.astype(int), 2)
            parts[strategy][name] = PartHistory(
                _past_figures(on_overall, off_overall),
                tuple(
                    YearFigures(int(year), _past_figures(by_year[2 * i + 1], by_year[2 * i]))
                    for i, year in enumerate(case_years)
                ),
            )
    return BacktestParts(analysis.as_of, parts)


def _past_figures(on: Summary, off: Summary) -> PartFigures:
    return PartFigures(_past_side(on), _past_side(off))


def _past_side(summary: Summary) -> SideFigures:
    mean = summary.mean_return
    return SideFigures(summary.cases, None if mean is None else 100 * mean, summary.positive_share)


# On what was logged


def outcomes_known_on(day: date, outcomes: Iterable[Outcome]) -> list[Outcome]:
    """Return the outcomes that were decided at the close of a day or before."""
    return [outcome for outcome in outcomes if outcome.target_date <= day]


def live_entries(entries: Iterable[LogEntry]) -> list[LogEntry]:
    """Return the entries that are cases: rated stocks, one per stock and scan date.

    Of several entries only the one logged first counts, as for outlooks. When it was logged does
    not matter: code computed the signals from the prices of the scan date. A stock that was logged
    only because the user holds it is no case.
    """
    first: dict[tuple[str, date], LogEntry] = {}
    for entry in entries:
        if entry.ratings and not entry.held_only:
            first.setdefault((entry.ticker, entry.scan_date), entry)
    return list(first.values())


def first_live_day(entries: Iterable[LogEntry], outcomes: Iterable[Outcome]) -> date | None:
    """Return the scan date of the oldest live case; None if there is no live case.

    Args:
        entries: The result of `live_entries`.
        outcomes: The outcomes that may be used (`outcomes_known_on`).
    """
    known = {(ticker, day) for ticker, day, _ in known_returns(outcomes)}
    return min(
        (entry.scan_date for entry in entries if (entry.ticker, entry.scan_date) in known),
        default=None,
    )


def live_figures(
    entries: Sequence[LogEntry], outcomes: Iterable[Outcome], horizon: int, is_on: IsOn
) -> LiveFigures:
    """Return what followed the logged stocks where something was on, and where it was off.

    Args:
        entries: The result of `live_entries`.
        outcomes: The outcomes that may be used (`outcomes_known_on`).
        horizon: Sessions over which the return is measured.
        is_on: Whether it was on in an entry. Entries for which that is not known do not count.
    """
    returns = known_returns(outcomes)
    sides: dict[bool, list[float]] = {True: [], False: []}
    dates: dict[date, dict[bool, list[float]]] = {}
    for entry in entries:
        change = returns.get((entry.ticker, entry.scan_date, horizon))
        side = is_on(entry)
        if change is not None and side is not None:
            sides[side].append(change)
            dates.setdefault(entry.scan_date, {True: [], False: []})[side].append(change)
    return LiveFigures(
        _live_side(sides[True]), _live_side(sides[False]), _date_differences(dates.values())
    )


def live_part_figures(
    entries: Sequence[LogEntry], outcomes: Sequence[Outcome], strategy: Strategy, settings: Settings
) -> dict[str, LiveFigures]:
    """Return the live figures of every part of a strategy, by its id.

    An entry holds no component scores. They are computed from its signals, by the function that
    the ratings use. So old entries count too, by the parts as the settings define them today.
    """
    if not entries:
        scores: Mapping[str, pd.DataFrame] = {}
    else:
        active = {
            name: pd.DataFrame({"on": [name in entry.signals for entry in entries]})
            for name in SIGNALS
        }
        scores = component_scores(active, settings.strategies.of(strategy))
    positions = {(entry.ticker, entry.scan_date): row for row, entry in enumerate(entries)}

    def is_on(name: str) -> IsOn:
        on = scores[name]["on"].to_numpy() >= settings.learning.part_on_score if entries else ()
        return lambda entry: bool(on[positions[entry.ticker, entry.scan_date]])

    horizon = part_horizon(strategy, settings)
    return {
        name: live_figures(entries, outcomes, horizon, is_on(name))
        for name in settings.strategies.of(strategy).components
    }


def quality_is_on(settings: Settings) -> IsOn:
    """Return the question whether company quality was high, by the limit of the parts."""

    def is_on(entry: LogEntry) -> bool | None:
        return None if entry.quality is None else entry.quality >= settings.learning.part_on_score

    return is_on


def _sign(difference: float | None) -> int:
    return 0 if difference is None else int(np.sign(without_rounding_errors(difference)))


def _date_differences(dates: Iterable[Mapping[bool, Sequence[float]]]) -> DateDifferences:
    differences = [
        fmean(sides[True]) - fmean(sides[False]) for sides in dates if sides[True] and sides[False]
    ]
    return DateDifferences(
        len(differences),
        fmean(differences) if differences else None,
        stdev(differences) if len(differences) > 1 else None,
    )


def _live_side(returns: Sequence[float]) -> SideFigures:
    if not returns:
        return SideFigures(0, None, None)
    return SideFigures(
        len(returns),
        fmean(returns),
        fmean(bool(is_gain(change)) for change in returns),
    )
