"""The figures of simulated trades. Returns and shares are fractions."""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from stock_scanner.config import PlanSettings
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.plans.simulation import ExitReason, SignalOutcome, Simulation


@dataclass(frozen=True)
class SignalCounts:
    """What became of the signals; the numbers after `signals` add up to it.

    Attributes:
        signals: Stock-days with a signal.
        trades: Signals that led to a trade, also one that is still open.
        ran_away: No trade, because the next open was above the buy limit.
        no_plan: No trade, because the rules gave no plan that day.
        ignored: No trade, because one was open in the stock.
        waiting: Signals on the last bar of a stock: the next session is still to come.
    """

    signals: int
    trades: int
    ran_away: int
    no_plan: int
    ignored: int
    waiting: int


@dataclass(frozen=True)
class ReturnFigures:
    """The returns of some trades after costs; None without a trade.

    `enough_trades` is false where there are too few to judge by.
    """

    trades: int
    enough_trades: bool
    gain_share: float | None
    mean_return: float | None
    median_return: float | None


@dataclass(frozen=True)
class TradeFigures(ReturnFigures):
    """More about trades that have ended.

    Attributes:
        mean_r: Mean result as a multiple of the risk; None for a plan without a stop-loss.
        mean_sessions: Sessions held, the days of buying and of selling included.
        median_sessions: The middle number of them.
        exit_shares: Share of the trades per reason that ended any of them.
        worst: The lowest return.
        best: The highest return.
        low_tail: The return that the worst `[plans] tail_share` of the trades did not exceed.
        high_tail: The return that the best ones reached.
    """

    mean_r: float | None
    mean_sessions: float | None
    median_sessions: float | None
    exit_shares: Mapping[ExitReason, float]
    worst: float | None
    best: float | None
    low_tail: float | None
    high_tail: float | None


@dataclass(frozen=True)
class HoldingComparison:
    """The plan against just holding, for the same purchases.

    Only trades count for which the result of holding is known. A trade of the plan that is
    still open is valued at the last close.
    """

    plan: ReturnFigures
    holding: ReturnFigures


@dataclass(frozen=True)
class SimulationFigures:
    """All figures of the trades of one simulation, or of those entered in one year.

    Attributes:
        counts: What became of the signals.
        stocks: Number of different stocks among the trades.
        entry_days: Number of different days on which they were entered.
        closed: The trades that have ended.
        open: The trades that have not, valued at the last close.
        comparison: The plan against just holding.
    """

    counts: SignalCounts
    stocks: int
    entry_days: int
    closed: TradeFigures
    open: ReturnFigures
    comparison: HoldingComparison


def simulation_figures(simulation: Simulation, plans: PlanSettings) -> SimulationFigures:
    """Return the figures of all trades of a simulation."""
    trades = simulation.trades
    is_open = (trades["reason"] == ExitReason.OPEN).to_numpy(dtype=bool)
    comparable = trades["holding_return"].notna().to_numpy()
    return SimulationFigures(
        counts=_signal_counts(simulation.signals["outcome"]),
        stocks=trades["ticker"].nunique(),
        entry_days=trades["entry_day"].nunique(),
        closed=_trade_figures(trades[~is_open], plans),
        open=_return_figures(trades["return"][is_open], plans),
        comparison=HoldingComparison(
            plan=_return_figures(trades["return"][comparable], plans),
            holding=_return_figures(trades["holding_return"][comparable], plans),
        ),
    )


def of_year(simulation: Simulation, year: int) -> Simulation:
    """Return the trades entered in a year, and the signals that belong to it."""
    trades, signals = simulation.trades, simulation.signals
    entered = pd.DatetimeIndex(trades["entry_day"]).year == year
    return Simulation(trades[entered], signals[signals["year"] == year])


def _signal_counts(outcomes: pd.Series) -> SignalCounts:
    numbers = np.bincount(outcomes.to_numpy(dtype=int), minlength=len(SignalOutcome))
    return SignalCounts(
        signals=len(outcomes),
        trades=int(numbers[SignalOutcome.TRADE]),
        ran_away=int(numbers[SignalOutcome.RAN_AWAY]),
        no_plan=int(numbers[SignalOutcome.NO_PLAN]),
        ignored=int(numbers[SignalOutcome.IGNORED]),
        waiting=int(numbers[SignalOutcome.WAITING]),
    )


def _return_figures(returns: pd.Series, plans: PlanSettings) -> ReturnFigures:
    values = returns.to_numpy(dtype=float)
    count = len(values)
    return ReturnFigures(
        trades=count,
        enough_trades=count >= plans.min_trades,
        gain_share=float((without_rounding_errors(values) > 0).mean()) if count else None,
        mean_return=float(values.mean()) if count else None,
        median_return=float(np.median(values)) if count else None,
    )


def _trade_figures(trades: pd.DataFrame, plans: PlanSettings) -> TradeFigures:
    returns = _return_figures(trades["return"], plans)
    if trades.empty:
        nothing = dict.fromkeys(
            [
                "mean_r",
                "mean_sessions",
                "median_sessions",
                "worst",
                "best",
                "low_tail",
                "high_tail",
            ]
        )
        return TradeFigures(**vars(returns), **nothing, exit_shares={})
    multiples = trades["r_multiple"]
    low_tail, high_tail = trades["return"].quantile([plans.tail_share, 1 - plans.tail_share])
    shares = trades["reason"].value_counts(normalize=True)
    return TradeFigures(
        **vars(returns),
        mean_r=float(multiples.mean()) if multiples.notna().all() else None,
        mean_sessions=float(trades["sessions"].mean()),
        median_sessions=float(trades["sessions"].median()),
        exit_shares={reason: float(shares[reason]) for reason in ExitReason if reason in shares},
        worst=float(trades["return"].min()),
        best=float(trades["return"].max()),
        low_tail=float(low_tail),
        high_tail=float(high_tail),
    )
