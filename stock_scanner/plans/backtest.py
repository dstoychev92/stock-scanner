"""The test of a plan on past prices: its trades after a signal, against two comparisons."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd

from stock_scanner.config import Settings
from stock_scanner.plans.figures import SimulationFigures, of_year, simulation_figures
from stock_scanner.plans.simulation import Simulation, holding_sessions, simulate
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.strategies import Strategy

_CHOSEN = "chosen"
_ANY_STOCK = "any_stock"


@dataclass(frozen=True)
class PlanPeriod:
    """The figures of one entry year, or of all years.

    Attributes:
        year: None for all years together.
        chosen: The trades after the entry signal.
        any_stock: The same rules with every eligible stock-day as the signal. It shows whether
            the entry signal adds anything to the rules.
    """

    year: int | None
    chosen: SimulationFigures
    any_stock: SimulationFigures


@dataclass(frozen=True)
class PlanBacktest:
    """How the plans of one strategy did in the past.

    Attributes:
        strategy: The strategy.
        first_day: The first day with an eligible stock; None if there is none.
        as_of: The last day of the prices.
        holding_sessions: After how many sessions "just holding" sells.
        cost_per_side: The cost taken when buying and when selling, as a fraction.
        tail_share: The share of the trades beyond the tail figures.
        min_trades: From how many trades on figures are enough to judge by.
        min_rating: The signs rating from which on the entry signal buys, for the texts.
        settings: All settings that the result depends on, by their section of the configuration.
        overall: All years together.
        years: One period per entry year, the oldest first.
    """

    strategy: Strategy
    first_day: date | None
    as_of: date | None
    holding_sessions: int
    cost_per_side: float
    tail_share: float
    min_trades: int
    min_rating: float
    settings: Mapping[str, Any]
    overall: PlanPeriod
    years: tuple[PlanPeriod, ...]


def trading_bars(
    bars_by_ticker: Mapping[str, pd.DataFrame], as_of: date
) -> dict[str, pd.DataFrame]:
    """Return adjusted bars up to a day, as `backtest_plan` needs them.

    Args:
        bars_by_ticker: Whole histories as `PriceStore.load_many` returns them, for example those
            of an analysis.
        as_of: The last day that counts.
    """
    # Adjusted with the whole history, then cut: see `adjusted_bars`.
    return {
        ticker: adjusted_bars(bars).loc[: pd.Timestamp(as_of)]
        for ticker, bars in bars_by_ticker.items()
    }


def backtest_plan(
    strategy: Strategy,
    bars_by_ticker: Mapping[str, pd.DataFrame],
    entry_signal: pd.DataFrame,
    eligible: pd.DataFrame,
    settings: Settings,
) -> PlanBacktest:
    """Test the rules of one strategy on past prices.

    Args:
        strategy: The strategy.
        bars_by_ticker: The result of `trading_bars`.
        entry_signal: On which days a plan would have been acted on; boolean, dates x tickers.
            Days on which a stock is not eligible do not count.
        eligible: Which stocks pass the universe filters; a frame of the same shape.
        settings: Application settings.
    """
    signals = {_CHOSEN: entry_signal & eligible, _ANY_STOCK: eligible}
    simulations = simulate(strategy, bars_by_ticker, signals, settings)
    return summarise_backtest(
        strategy, simulations[_CHOSEN], simulations[_ANY_STOCK], bars_by_ticker, eligible, settings
    )


def summarise_backtest(
    strategy: Strategy,
    chosen: Simulation,
    any_stock: Simulation,
    bars_by_ticker: Mapping[str, pd.DataFrame],
    eligible: pd.DataFrame,
    settings: Settings,
) -> PlanBacktest:
    """Return the result of two simulations; the other arguments are those of `backtest_plan`."""
    plans = settings.plans
    days = eligible.index[eligible.any(axis=1)]
    last_days = [bars.index[-1] for bars in bars_by_ticker.values() if not bars.empty]
    years = sorted({int(year) for year in any_stock.signals["year"]})
    return PlanBacktest(
        strategy=strategy,
        first_day=days[0].date() if len(days) else None,
        as_of=max(last_days).date() if last_days else None,
        holding_sessions=holding_sessions(strategy, plans),
        cost_per_side=plans.cost_per_side,
        tail_share=plans.tail_share,
        min_trades=plans.min_trades,
        min_rating=settings.strategies.min_rating,
        settings={
            "plans": plans.model_dump(mode="json"),
            "signals": settings.signals.model_dump(mode="json"),
            "strategies": {
                "min_rating": settings.strategies.min_rating,
                strategy.value: settings.strategies.of(strategy).model_dump(mode="json"),
            },
            "filters": settings.universe.filters.model_dump(mode="json"),
        },
        overall=PlanPeriod(
            None, simulation_figures(chosen, plans), simulation_figures(any_stock, plans)
        ),
        years=tuple(
            PlanPeriod(
                year,
                simulation_figures(of_year(chosen, year), plans),
                simulation_figures(of_year(any_stock, year), plans),
            )
            for year in years
        ),
    )
