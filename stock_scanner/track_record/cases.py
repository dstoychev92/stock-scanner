"""Which logged entries count as outlooks, and which of them can be scored. Pure functions."""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from stock_scanner.explain.base_rate import BaseRate
from stock_scanner.explain.schema import MIN_PROBABILITY, Direction
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome, OutcomeState, direction_came_true

OutcomeKey = tuple[str, date, int]
SessionAfter = Callable[[date, int], date]


@dataclass(frozen=True)
class Forecast:
    """A direction and how likely it is said to be, in percent."""

    direction: Direction
    probability_percent: float


@dataclass(frozen=True)
class ScoredForecast:
    """A forecast whose outcome is known."""

    probability_percent: float
    came_true: bool


@dataclass(frozen=True)
class OutlookCounts:
    """How far the scoring of some forecasts is, for one horizon or for all together.

    Attributes:
        horizon: Sessions to the end; None for all horizons together.
        logged: All forecasts; the sum of the three that follow.
        scored: Those with a known outcome.
        waiting: Those whose outcome is not known yet.
        unavailable: Those whose outcome will never be known.
        next_due: The earliest session at whose close a waiting one is decided; None if none
            waits. It is in the past if the price for it has not come yet.
    """

    horizon: int | None
    logged: int
    scored: int
    waiting: int
    unavailable: int
    next_due: date | None


def model_outlooks(entries: Iterable[LogEntry]) -> list[LogEntry]:
    """Return the entries whose outlook counts for an AI model.

    Samples never count. Of several entries of a stock for one scan date by the same model,
    only the one logged first counts, whatever horizon the others chose: a later one could
    otherwise replace an outlook that began to look wrong.

    Args:
        entries: Entries in the order of the log.
    """
    return _first_of_each(
        (entry for entry in entries if entry.explanation and not entry.explanation.is_sample),
        lambda entry: (entry.ticker, entry.scan_date, model_of(entry)),
    )


def base_rate_outlooks(entries: Iterable[LogEntry]) -> list[LogEntry]:
    """Return the entries whose base rates count, whoever wrote the text beside them.

    Of several entries of a stock for one scan date, only the one logged first counts.

    Args:
        entries: Entries in the order of the log.
    """
    return _first_of_each(
        (entry for entry in entries if entry.explanation and entry.explanation.base_rates),
        lambda entry: (entry.ticker, entry.scan_date),
    )


def model_of(entry: LogEntry) -> tuple[str, str]:
    """Return provider and id of the model that was asked for the explanation of an entry."""
    return entry.explanation.provider, entry.explanation.model


def outlook_horizon(entry: LogEntry) -> int:
    """Return the horizon of the outlook of an explained entry, in sessions."""
    return entry.explanation.content.outlook.horizon_sessions


def known_returns(outcomes: Iterable[Outcome]) -> dict[OutcomeKey, float]:
    """Return the known returns in percent by ticker, scan date and horizon."""
    return {
        (outcome.ticker, outcome.scan_date, outcome.horizon): outcome.return_percent
        for outcome in outcomes
        if outcome.state == OutcomeState.KNOWN
    }


def model_forecast(entry: LogEntry) -> Forecast:
    """Return what the outlook of an explained entry says."""
    outlook = entry.explanation.content.outlook
    return Forecast(outlook.direction, outlook.probability_percent)


def base_rate_forecast(rate: BaseRate) -> Forecast:
    """Return what the base rate alone says: the more frequent direction; at 50% "above"."""
    above = rate.above_percent >= MIN_PROBABILITY
    direction = Direction.ABOVE if above else Direction.BELOW
    return Forecast(direction, rate.percent(direction))


def scored(forecast: Forecast, return_percent: float) -> ScoredForecast:
    """Compare a forecast with the return. With a return of zero no direction came true."""
    return ScoredForecast(
        forecast.probability_percent, direction_came_true(forecast.direction, return_percent)
    )


def count_outlooks(
    wanted: Sequence[OutcomeKey],
    outcomes: Mapping[OutcomeKey, Outcome],
    horizons: Collection[int],
    session_after: SessionAfter,
) -> list[OutlookCounts]:
    """Count forecasts by the state of their outcomes: all horizons together, then each.

    Args:
        wanted: Ticker, scan date and horizon of every forecast.
        outcomes: The stored outcomes.
        horizons: The horizons to list.
        session_after: Returns the session a number of sessions after a date.
    """
    counts = []
    for horizon in (None, *horizons):
        keys = [key for key in wanted if horizon in (None, key[2])]
        waiting = [key for key in keys if key not in outcomes]
        known = sum(key in outcomes and outcomes[key].state == OutcomeState.KNOWN for key in keys)
        counts.append(
            OutlookCounts(
                horizon=horizon,
                logged=len(keys),
                scored=known,
                waiting=len(waiting),
                unavailable=len(keys) - known - len(waiting),
                next_due=min(
                    (session_after(day, sessions) for day, sessions in {k[1:] for k in waiting}),
                    default=None,
                ),
            )
        )
    return counts


def _first_of_each(
    entries: Iterable[LogEntry], key: Callable[[LogEntry], tuple[object, ...]]
) -> list[LogEntry]:
    first: dict[tuple[object, ...], LogEntry] = {}
    for entry in entries:
        first.setdefault(key(entry), entry)
    return list(first.values())
