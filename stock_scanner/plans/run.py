"""Tests the plans of all strategies on an analysis of the universe. Stores nothing."""

from collections.abc import Mapping

import pandas as pd

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.config import Settings
from stock_scanner.plans.backtest import PlanBacktest, backtest_plan, trading_bars
from stock_scanner.rating import fits
from stock_scanner.strategies import Strategy


def entry_signals(analysis: UniverseAnalysis, min_rating: float) -> dict[Strategy, pd.DataFrame]:
    """Return per strategy the days on which its plan would have been acted on.

    Those are the days on which the strategy fitted the stock by the signs part of its rating:
    company quality of the past is not known. A stock that was not eligible has no rating, so it
    never counts. This was fixed before the test was first run on real prices.

    Args:
        analysis: The analysis of a preset.
        min_rating: The rating from which on a strategy fits (`[strategies] min_rating`).
    """
    return {strategy: fits(signs, min_rating) for strategy, signs in analysis.signs.items()}


def run_plan_tests(
    analysis: UniverseAnalysis, settings: Settings
) -> Mapping[Strategy, PlanBacktest]:
    """Test the plan of every strategy as of the date of an analysis.

    Args:
        analysis: The analysis of a preset.
        settings: Application settings, the same as those of the analysis.
    """
    bars = trading_bars(analysis.bars, analysis.as_of)
    signals = entry_signals(analysis, settings.strategies.min_rating)
    return {
        strategy: backtest_plan(strategy, bars, signal, analysis.signals.eligible, settings)
        for strategy, signal in signals.items()
    }
