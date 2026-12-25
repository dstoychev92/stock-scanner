"""Fits the model that is in use, checks it on later years, and says when it is due again."""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import numpy as np

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.backtest.cases import case_source, first_row
from stock_scanner.chance.base_breakout import GroupReturns, base_breakout_returns
from stock_scanner.chance.cases import ChanceCases, StockDays, stock_days, training_cases
from stock_scanner.chance.check import HorizonCheck, check_horizon, has_enough_sessions
from stock_scanner.chance.features import (
    FEATURES_VERSION,
    FeatureUnit,
    feature_registry,
)
from stock_scanner.chance.model import ChanceError, Scorecard, fit_scorecard, ridge_penalty
from stock_scanner.config import Settings

# Settings that say what is a time span or when a fit is due, not how it is estimated.
_DISPLAY_SETTINGS = {"refit_days", "min_edge_points"}


@dataclass(frozen=True)
class ChanceModel:
    """Everything about a fitted model. The chances of a scan come from its scorecards.

    Attributes:
        fitted_at: When it was fitted.
        as_of: The newest date that it was fitted to.
        first_date: The first day of a case.
        preset: The stocks that it was fitted to.
        version: What `model_version` was.
        scorecards: One per horizon, the shortest first.
        checks: The check on later years of each.
        base_breakouts: What followed breakouts from a long low base. It is not in the model.
        id: Its number in the store; None before it is stored. It is not compared.
    """

    fitted_at: datetime
    as_of: date
    first_date: date
    preset: str
    version: str
    scorecards: tuple[Scorecard, ...]
    checks: tuple[HorizonCheck, ...]
    base_breakouts: tuple[GroupReturns, ...]
    id: int | None = field(default=None, compare=False)

    def scorecard(self, horizon: int) -> Scorecard:
        """Return the scorecard of one of its horizons."""
        return next(entry for entry in self.scorecards if entry.horizon == horizon)

    def check(self, horizon: int) -> HorizonCheck:
        """Return the check of one of its horizons."""
        return next(entry for entry in self.checks if entry.horizon == horizon)


def model_version(settings: Settings) -> str:
    """Return a text that changes with everything that a stored model depends on.

    That is how the features are computed, which stock-days count, and how the model is fitted
    and checked. A model of another version must not be applied.
    """
    parts = [
        list(feature_registry(settings)),
        settings.signals.model_dump(mode="json"),
        settings.universe.filters.model_dump(mode="json"),
        settings.universe.benchmark,
        settings.market_conditions.model_dump(mode="json"),
        settings.chance.model_dump(mode="json", exclude=_DISPLAY_SETTINGS),
    ]
    digest = hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()
    return f"{FEATURES_VERSION}-{digest[:12]}"


def is_usable(model: ChanceModel | None, preset: str, settings: Settings) -> bool:
    """Return whether a stored model can state chances for a preset with these settings."""
    return model is not None and model.preset == preset and model.version == model_version(settings)


def is_due(model: ChanceModel | None, preset: str, settings: Settings, moment: datetime) -> bool:
    """Return whether a model has to be fitted: there is no usable one, or it is too old."""
    if model is None or not is_usable(model, preset, settings):
        return True
    return moment >= next_fit(model, settings)


def next_fit(model: ChanceModel, settings: Settings) -> datetime:
    """Return from when on the next run fits a usable model again."""
    return model.fitted_at + timedelta(days=settings.chance.refit_days)


def has_enough_history(analysis: UniverseAnalysis, settings: Settings) -> bool:
    """Return whether an analysis is long enough to fit every horizon."""
    eligible = analysis.signals.eligible.any(axis=1).to_numpy()
    as_of = first_row(analysis.signals.eligible.index, analysis.as_of)
    # Only the windows of these days end by the as-of date, also those of the longest horizon.
    known = eligible[: max(as_of + 1 - max(settings.chance.horizons), 0)]
    return int(known.sum()) >= settings.chance.min_training_sessions


def fit_model(analysis: UniverseAnalysis, settings: Settings, moment: datetime) -> ChanceModel:
    """Fit one scorecard per horizon to all cases with a known outcome, and check each.

    Args:
        analysis: The analysis of a preset. Bars after its date are ignored.
        settings: Application settings, the same as those of the analysis.
        moment: The current time.

    Raises:
        ChanceError: If the history is too short.
    """
    source = case_source(analysis, settings)
    days = stock_days(analysis, source, settings)
    config = settings.chance
    scorecards, checks = [], []
    for horizon, step in zip(config.horizons, config.case_steps, strict=True):
        cases = days.cases(horizon)
        end = len(days.dates)
        if not has_enough_sessions(cases, horizon, end, config):
            raise ChanceError(
                f"the price history has fewer than {config.min_training_sessions} sessions with "
                f"rated stocks whose price {horizon} sessions later is known"
            )
        fitter = _Fitter(days, horizon, settings)
        scorecards.append(fitter.fit(training_cases(cases, horizon, step, end)))
        checks.append(check_horizon(cases, horizon, step, days.dates, fitter.fit, config))
    return ChanceModel(
        fitted_at=moment,
        as_of=analysis.as_of,
        first_date=days.dates[days.rows[0]].date(),
        preset=analysis.preset,
        version=model_version(settings),
        scorecards=tuple(scorecards),
        checks=tuple(checks),
        base_breakouts=base_breakout_returns(analysis, source, days, settings),
    )


class _Fitter:
    """Fits scorecards of one horizon, always in the same way."""

    def __init__(self, days: StockDays, horizon: int, settings: Settings) -> None:
        registry = feature_registry(settings)
        self._names = days.features
        self._flags = [registry[name].unit == FeatureUnit.FLAG for name in days.features]
        self._horizon = horizon
        self._config = settings.chance

    def fit(self, cases: ChanceCases) -> Scorecard:
        """Fit to some cases, with the penalty that belongs to the time they cover."""
        if not len(cases.rows):
            raise ChanceError(f"there are no past cases of {self._horizon} sessions")
        config = self._config
        covered = int(np.ptp(cases.rows)) + 1
        return fit_scorecard(
            self._names,
            self._flags,
            cases.values,
            cases.gained,
            self._horizon,
            config.ranges,
            ridge_penalty(covered, self._horizon, config.independent_stocks, config.typical_effect),
        )
