"""Builders for the tests of the chance of gain."""

from datetime import UTC, datetime

import numpy as np
import pandas as pd

from stock_scanner.analysis import UniverseAnalysis, analyse_bars
from stock_scanner.chance.cases import ChanceCases
from stock_scanner.chance.fit import ChanceModel, fit_model
from stock_scanner.config import Settings
from tests.helpers import tune
from tests.test_universe_signals import random_bars

FITTED = datetime(2017, 9, 10, 8, tzinfo=UTC)
TICKERS = ("AAA", "BBB", "CCC", "DDD", "EEE", "FFF")


def quick(settings: Settings) -> Settings:
    """Settings with short horizons, so that 700 sessions are enough for a model and a check."""
    return tune(
        settings,
        "chance",
        horizons=[2, 5, 10, 20],
        default_horizon=5,
        case_steps=[1, 2, 3, 4],
        min_training_sessions=60,
    )


def random_market(settings: Settings, sessions: int = 700) -> UniverseAnalysis:
    """The analysis of six random walks, a benchmark and a volatility index."""
    bars = {ticker: random_bars(seed, sessions) for seed, ticker in enumerate(TICKERS)}
    members = pd.DataFrame({"name": TICKERS, "sector": "Tech"}, index=list(TICKERS))
    volatility = random_bars(98, sessions)
    return analyse_bars(
        bars, random_bars(99, sessions), volatility, settings, members=members, preset="small"
    )


def random_model(settings: Settings) -> ChanceModel:
    """A model with its check, fitted to the random market."""
    return fit_model(random_market(settings), settings, FITTED)


def make_cases(
    returns: list[float], values: list[list[float]] | None = None, rows: list[int] | None = None
) -> ChanceCases:
    """Cases of one stock with these returns; by default on consecutive days."""
    count = len(returns)
    table = np.zeros((count, 1)) if values is None else np.array(values, dtype=float)
    positions = np.arange(count) if rows is None else np.array(rows)
    return ChanceCases(table, np.array(returns, dtype=float), positions, np.zeros(count, dtype=int))


def brief(settings: Settings) -> Settings:
    """Settings with which 300 sessions are enough for a model, but not for a test year."""
    return tune(
        settings,
        "chance",
        horizons=[1, 2, 3, 5],
        default_horizon=2,
        case_steps=[1, 1, 1, 1],
        min_training_sessions=20,
    )
