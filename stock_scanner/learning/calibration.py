"""The record of one model, as it is told to that model. Pure."""

from collections.abc import Iterable
from datetime import date

from stock_scanner.config import Settings
from stock_scanner.explain.guidance import OwnRecord, RecordBand
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome
from stock_scanner.learning.summary import ScoredOutlook, scored_outlooks
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.track_record.cases import model_of, outlook_horizon
from stock_scanner.track_record.figures import forecast_figures


def outlooks_of_model(
    provider: str,
    model: str,
    entries: Iterable[LogEntry],
    outcomes: Iterable[Outcome],
    day: date,
    settings: Settings,
    calendar: MarketCalendar,
) -> list[ScoredOutlook]:
    """Return the scored outlooks of one model that count and were decided by a day.

    Args:
        provider: The provider of the model, as it is logged.
        model: Its id.
        entries: Entries with an explanation, in the order of the log.
        outcomes: The stored outcomes.
        day: The scan date of the call that the record is for. Later outcomes are left out, also
            if they are stored by now: a text about a day must not know more than that day.
        settings: Application settings.
        calendar: The sessions of the exchange.
    """
    return [
        own
        for own in scored_outlooks(entries, outcomes, day, settings.track_record, calendar)
        if model_of(own.entry) == (provider, model)
    ]


def own_record(outlooks: list[ScoredOutlook], day: date, settings: Settings) -> OwnRecord | None:
    """Return the record of a model; None with fewer than `[learning] min_scored` outlooks.

    Args:
        outlooks: The result of `outlooks_of_model` for the same day.
        day: The day that it is as of.
        settings: The least number of outlooks, the horizons and the bands of probability.
    """
    if len(outlooks) < settings.learning.min_scored:
        return None
    bands = []
    for horizon in settings.backtest.horizons:
        own = [entry.forecast for entry in outlooks if outlook_horizon(entry.entry) == horizon]
        for band in forecast_figures(own, settings.track_record).bands:
            if band.cases:
                came_true = round(band.true_share * band.cases)
                bands.append(RecordBand(horizon, band.lower, band.upper, band.cases, came_true))
    return OwnRecord(
        until=day,
        cases=len(outlooks),
        came_true=sum(entry.forecast.came_true for entry in outlooks),
        bands=tuple(bands),
    )
