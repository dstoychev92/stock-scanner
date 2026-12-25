"""Turns the figures on scored forecasts into JSON shapes, for outlooks and chances of gain."""

from dataclasses import asdict

from stock_scanner.api.schemas import (
    CalibrationBandOut,
    ForecastFiguresOut,
    MissingFiguresOut,
    OutlookCountsOut,
)
from stock_scanner.config import Settings
from stock_scanner.track_record.cases import OutlookCounts
from stock_scanner.track_record.figures import ForecastFigures
from stock_scanner.track_record.texts import band_name, missing_figures


def counts_response(counts: OutlookCounts) -> OutlookCountsOut:
    """Return how far the scoring of some forecasts is."""
    values = asdict(counts)
    del values["late"]
    return OutlookCountsOut(**values)


def missing_response(
    counts: OutlookCounts, what: str, settings: Settings
) -> MissingFiguresOut | None:
    """Return why there are no figures; None if there are."""
    missing = missing_figures(counts, what, settings.backtest.horizons)
    return None if missing is None else MissingFiguresOut(**asdict(missing))


def figures_response(figures: ForecastFigures) -> ForecastFiguresOut:
    """Return the figures of some scored forecasts."""
    return ForecastFiguresOut(
        cases=figures.cases,
        true_share=figures.true_share,
        mean_probability=figures.mean_probability,
        brier_score=figures.brier_score,
        enough_cases=figures.enough_cases,
        bands=[CalibrationBandOut(name=band_name(band), **asdict(band)) for band in figures.bands],
    )
