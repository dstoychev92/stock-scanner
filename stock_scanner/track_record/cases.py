"""Which logged entries count as outlooks, and which of them can be scored. Pure functions."""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from stock_scanner.config import TrackRecordSettings
from stock_scanner.explain.base_rate import BaseRate
from stock_scanner.explain.schema import MIN_PROBABILITY, Direction
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome, OutcomeState, direction_came_true
from stock_scanner.market_calendar import MarketCalendar

OutcomeKey = tuple[str, date, int]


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
        logged: All forecasts that count; the sum of the three that follow.
        scored: Those with a known outcome.
        waiting: Those whose outcome is not known yet.
        unavailable: Those whose outcome will never be known.
        next_due: The earliest session at whose close a waiting one is decided; None if none
            waits. It is in the past if the price for it has not come yet.
        late: Outlooks that were logged too late and do not count (`late_outlooks`). They are
            not part of `logged`.
    """

    horizon: int | None
    logged: int
    scored: int
    waiting: int
    unavailable: int
    next_due: date | None
    late: int


def logged_late(entry: LogEntry, settings: TrackRecordSettings, calendar: MarketCalendar) -> bool:
    """Return whether an entry was logged too late for its outlook to count.

    It is in time before the close of the session `[track_record] late_after_sessions` sessions
    after its scan date. From then on its writer could know how the price has moved.
    """
    last = calendar.session_after(entry.scan_date, settings.late_after_sessions)
    return entry.logged_at >= calendar.session_close(last)


def model_outlooks(
    entries: Iterable[LogEntry], settings: TrackRecordSettings, calendar: MarketCalendar
) -> list[LogEntry]:
    """Return the entries whose outlook counts for an AI model.

    Samples and entries that were logged late never count. Of several entries of a stock for one
    scan date by the same model, only the one logged first counts, whatever horizon the others
    chose: a later one could otherwise replace an outlook that began to look wrong.

    Args:
        entries: Entries in the order of the log.
        settings: When an entry is late.
        calendar: The sessions of the exchange.
    """
    in_time = (entry for entry in entries if not logged_late(entry, settings, calendar))
    return list(_by_model(in_time).values())


def late_outlooks(
    entries: Sequence[LogEntry], settings: TrackRecordSettings, calendar: MarketCalendar
) -> list[LogEntry]:
    """Return the outlooks of AI models that do not count because they were logged late.

    One per stock, scan date and model, the first one, and only if no entry of the three was
    in time: beside one that counts, a late one is only a repetition.

    Args:
        entries: Entries in the order of the log.
        settings: When an entry is late.
        calendar: The sessions of the exchange.
    """
    counted = _by_model(model_outlooks(entries, settings, calendar))
    return [entry for key, entry in _by_model(entries).items() if key not in counted]


def base_rate_outlooks(entries: Iterable[LogEntry]) -> list[LogEntry]:
    """Return the entries whose base rates count, whoever wrote the text beside them.

    Of several entries of a stock for one scan date, only the one logged first counts. One that
    was logged late counts too: code computes a base rate from the data of the scan date, so it
    cannot know what came later.

    Args:
        entries: Entries in the order of the log.
    """
    first = _first_of_each(
        (entry for entry in entries if entry.explanation and entry.explanation.base_rates),
        lambda entry: (entry.ticker, entry.scan_date),
    )
    return list(first.values())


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
    calendar: MarketCalendar,
    late: Sequence[int] = (),
) -> list[OutlookCounts]:
    """Count forecasts by the state of their outcomes: all horizons together, then each.

    Args:
        wanted: Ticker, scan date and horizon of every forecast.
        outcomes: The stored outcomes.
        horizons: The horizons to list.
        calendar: The sessions of the exchange.
        late: The horizons of the outlooks that do not count because they were logged late.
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
                    (
                        calendar.session_after(day, sessions)
                        for day, sessions in {k[1:] for k in waiting}
                    ),
                    default=None,
                ),
                late=sum(horizon in (None, sessions) for sessions in late),
            )
        )
    return counts


def _by_model(entries: Iterable[LogEntry]) -> dict[tuple[object, ...], LogEntry]:
    """Return the first outlook of every stock, scan date and AI model."""
    return _first_of_each(
        (entry for entry in entries if entry.explanation and not entry.explanation.is_sample),
        lambda entry: (entry.ticker, entry.scan_date, model_of(entry)),
    )


def _first_of_each(
    entries: Iterable[LogEntry], key: Callable[[LogEntry], tuple[object, ...]]
) -> dict[tuple[object, ...], LogEntry]:
    first: dict[tuple[object, ...], LogEntry] = {}
    for entry in entries:
        first.setdefault(key(entry), entry)
    return first
