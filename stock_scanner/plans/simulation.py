"""What the rules of the plans would have done on past prices, trade by trade.

Entry is at the open of the session after the signal. The open is the first price of a session, so
an open beyond a level decides. What came first after it a daily bar does not tell: then the
outcome that is worse for the trade counts. The stock's own bars are the sessions and
all prices are adjusted, so dividends are part of a return.
"""

from bisect import bisect_left
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum, StrEnum

import numpy as np
import pandas as pd

from stock_scanner.config import PlanSettings, Settings
from stock_scanner.plans.rules import (
    CLOSE,
    HAS_PLAN,
    HIGH,
    day_values,
    entry_limit,
    exit_level,
    fixed_exit_settings,
    fixed_levels,
    no_plan_reasons,
    stop_candidates,
    within_limit,
)
from stock_scanner.strategies import Strategy


class SignalOutcome(IntEnum):
    """What became of a signal. Every signal has exactly one."""

    TRADE = 0
    RAN_AWAY = 1
    NO_PLAN = 2
    IGNORED = 3
    WAITING = 4


class ExitReason(StrEnum):
    """Why a trade ended; `OPEN` if it has not."""

    TARGET = "target"
    STOP = "stop"
    TIME_LIMIT = "time_limit"
    MOVING_EXIT = "moving_exit"
    OPEN = "open"


_REASONS = list(ExitReason)

TRADE_COLUMNS = [
    "ticker",
    "signal_day",
    "entry_day",
    "exit_day",
    "entry",
    "stop",
    "target",
    "exit",
    "reason",
    "sessions",
    "return",
    "r_multiple",
    "holding_return",
]


@dataclass(frozen=True)
class Simulation:
    """The trades of one strategy after one kind of signal.

    Attributes:
        trades: One row per trade with the `TRADE_COLUMNS`. `entry` and `exit` are the adjusted
            prices before costs; an open trade has the last close as its exit and is valued as if
            sold there. `sessions` counts the days of buying and of selling. `return` is a
            fraction after costs and `r_multiple` the same result divided by the risk. `stop`,
            `target` and `r_multiple` are NaN for the long-term plan. `holding_return` is the
            result of the same purchase sold at the close after `holding_sessions` sessions, NaN
            if the prices do not reach that far.
        signals: One row per signal: `year` and `outcome`, a `SignalOutcome`. The year is that of
            the session after the signal, in which a trade is entered; of the signal itself if
            that session is still to come.
    """

    trades: pd.DataFrame
    signals: pd.DataFrame


@dataclass(frozen=True)
class Exits:
    """How trades end. Aligned arrays; `reason` is a position in `_REASONS`.

    A trade that has not ended has the last bar and its close.
    """

    bar: np.ndarray
    price: np.ndarray
    reason: np.ndarray

    def reason_of(self, trade: int) -> ExitReason:
        """Return why one of the trades ended."""
        return _REASONS[self.reason[trade]]


@dataclass(frozen=True)
class _PossibleTrades:
    """The trade after each day of one stock on which one would be entered.

    Attributes:
        outcome: Per bar `TRADE`, or why no trade can follow a signal on it.
        row: Per bar the position of its trade in the other arrays.
    """

    outcome: np.ndarray
    row: np.ndarray
    entry: np.ndarray
    stop: np.ndarray
    target: np.ndarray
    exits: Exits


def holding_sessions(strategy: Strategy, plans: PlanSettings) -> int:
    """Return after how many sessions "just holding" sells: the time limit where there is one."""
    rules = fixed_exit_settings(strategy, plans)
    return plans.long_term.compare_sessions if rules is None else rules.max_sessions


def simulate(
    strategy: Strategy,
    bars_by_ticker: Mapping[str, pd.DataFrame],
    signals: Mapping[str, pd.DataFrame],
    settings: Settings,
) -> dict[str, Simulation]:
    """Return the trades that the rules of a strategy would have made.

    A stock has one trade at a time: signals while one is open are ignored. A signal on the day
    of the sale counts again, because the plan is made after its close.

    Args:
        strategy: The strategy.
        bars_by_ticker: Adjusted bars per ticker without missing prices, cut off after the last
            day that counts.
        signals: By a name of choice, on which days a plan is acted on: boolean frames, dates x
            tickers, with a column for every ticker. Days on which a stock has no bar are left
            out. The caller leaves out days on which the stock is not eligible.
        settings: Application settings.

    Returns:
        A simulation per name in `signals`.
    """
    trades: dict[str, list[pd.DataFrame]] = {name: [] for name in signals}
    outcomes: dict[str, list[pd.DataFrame]] = {name: [] for name in signals}
    for ticker, bars in bars_by_ticker.items():
        if bars.empty:
            continue
        possible = _possible_trades(strategy, bars, settings)
        entry_years = bars.index.year.to_numpy()[
            np.minimum(np.arange(len(bars)) + 1, len(bars) - 1)
        ]
        for name, frame in signals.items():
            days = np.flatnonzero(_on_bars(frame, ticker, bars.index))
            if not len(days):
                continue
            chosen, outcome = _one_at_a_time(days, possible, len(bars))
            outcomes[name].append(pd.DataFrame({"year": entry_years[days], "outcome": outcome}))
            if len(chosen):
                trades[name].append(_trade_rows(ticker, bars, chosen, possible, strategy, settings))
    return {
        name: Simulation(
            trades=_joined(trades[name], TRADE_COLUMNS),
            signals=_joined(outcomes[name], ["year", "outcome"]),
        )
        for name in signals
    }


def _joined(frames: list[pd.DataFrame], columns: list[str]) -> pd.DataFrame:
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=columns)


def _on_bars(frame: pd.DataFrame, ticker: str, dates: pd.DatetimeIndex) -> np.ndarray:
    """Return the signals of one stock on the dates of its bars."""
    rows = frame.index.get_indexer(dates)
    values = frame.iloc[:, frame.columns.get_loc(ticker)].to_numpy(dtype=bool)
    return (rows >= 0) & values[rows]


def _possible_trades(strategy: Strategy, bars: pd.DataFrame, settings: Settings) -> _PossibleTrades:
    """Return the trade that would follow a signal on each day, as if there were no other."""
    plans = settings.plans
    values = day_values(strategy, bars, settings)
    opens = bars["open"].to_numpy(dtype=float)
    next_open = np.append(opens[1:], np.nan)

    outcome = np.full(len(bars), SignalOutcome.TRADE, dtype=np.int8)
    limit = entry_limit(strategy, plans)
    outcome[~within_limit(next_open, values[CLOSE].to_numpy(), limit)] = SignalOutcome.RAN_AWAY
    outcome[-1] = SignalOutcome.WAITING
    outcome[no_plan_reasons(strategy, values, plans) != HAS_PLAN] = SignalOutcome.NO_PLAN

    days = np.flatnonzero(outcome == SignalOutcome.TRADE)
    row = np.full(len(bars), -1)
    row[days] = np.arange(len(days))
    entry = next_open[days]
    rules = fixed_exit_settings(strategy, plans)
    if rules is None:
        level = exit_level(values, plans.long_term).to_numpy()
        unknown = np.full(len(days), np.nan)
        exits = moving_exits(bars, days + 1, level)
        return _PossibleTrades(outcome, row, entry, unknown, unknown, exits)
    chosen = values.iloc[days]
    levels = fixed_levels(
        entry, stop_candidates(strategy, chosen, plans), chosen[HIGH].to_numpy(), rules
    )
    exits = fixed_exits(bars, days + 1, levels.stop, levels.target, rules.max_sessions)
    return _PossibleTrades(outcome, row, entry, levels.stop, levels.target, exits)


def _never_ending(bars: pd.DataFrame, count: int) -> Exits:
    """Return trades that are still open, valued at the last close."""
    return Exits(
        bar=np.full(count, len(bars) - 1),
        price=np.full(count, bars["close"].iloc[-1], dtype=float),
        reason=np.full(count, _REASONS.index(ExitReason.OPEN)),
    )


def fixed_exits(
    bars: pd.DataFrame,
    entry_bars: np.ndarray,
    stop: np.ndarray,
    target: np.ndarray,
    max_sessions: int,
) -> Exits:
    """Return how trades with a stop-loss, a sell level and a time limit end.

    An open at or beyond a level is where the trade is sold. If a session reaches both levels only
    after its open, the order is unknown and the stop counts. The test of the plans and the plan of
    a recorded purchase both use it.
    """
    opens, highs, lows, closes = (
        bars[column].to_numpy(dtype=float) for column in ("open", "high", "low", "close")
    )
    exits = _never_ending(bars, len(entry_bars))
    stop_reason, target_reason = (
        _REASONS.index(reason) for reason in (ExitReason.STOP, ExitReason.TARGET)
    )
    running = np.arange(len(entry_bars))
    for held in range(max_sessions):
        running = running[entry_bars[running] + held < len(bars)]
        if not len(running):
            break
        bar = entry_bars[running] + held
        opened, stop_price, target_price = opens[bar], stop[running], target[running]
        # The first condition that holds decides.
        conditions = [
            opened <= stop_price,
            opened >= target_price,
            lows[bar] <= stop_price,
            highs[bar] >= target_price,
        ]
        price = np.select(conditions, [opened, opened, stop_price, target_price], closes[bar])
        reason = np.select(
            conditions, [stop_reason, target_reason] * 2, _REASONS.index(ExitReason.TIME_LIMIT)
        )
        ended = np.any(conditions, axis=0) | (held == max_sessions - 1)
        exits.bar[running[ended]] = bar[ended]
        exits.price[running[ended]] = price[ended]
        exits.reason[running[ended]] = reason[ended]
        running = running[~ended]
    return exits


def first_closes_below(
    bars: pd.DataFrame, start_bars: np.ndarray, level: np.ndarray | float
) -> np.ndarray:
    """Return the first bar from each start on that closes below a level; `len(bars)` if none does.

    Args:
        bars: The bars of one stock.
        start_bars: Positions of the first bars that count.
        level: One level, or one per bar.
    """
    below = np.flatnonzero(bars["close"].to_numpy(dtype=float) < level)
    return np.append(below, len(bars))[np.searchsorted(below, start_bars)]


def moving_exits(bars: pd.DataFrame, entry_bars: np.ndarray, level: np.ndarray) -> Exits:
    """Return how trades end that are sold at the open after the first close below a level."""
    exits = _never_ending(bars, len(entry_bars))
    # A close below the level on the last bar is sold in a session that is still to come.
    sale = first_closes_below(bars, entry_bars, level) + 1
    ended = sale < len(bars)
    exits.bar[ended] = sale[ended]
    exits.price[ended] = bars["open"].to_numpy(dtype=float)[sale[ended]]
    exits.reason[ended] = _REASONS.index(ExitReason.MOVING_EXIT)
    return exits


def _one_at_a_time(
    days: np.ndarray, possible: _PossibleTrades, bar_count: int
) -> tuple[np.ndarray, np.ndarray]:
    """Return the days whose trade is made, and what became of the signal of every day.

    Args:
        days: The bars with a signal, in order.
        possible: The trades of the stock.
        bar_count: Number of bars of the stock.
    """
    outcome = possible.outcome[days].copy()
    positions = np.flatnonzero(outcome == SignalOutcome.TRADE)
    tradable = days[positions].tolist()
    is_open = possible.exits.reason == _REASONS.index(ExitReason.OPEN)
    # The first day on which a signal counts again after each possible trade.
    free_again = np.where(is_open, bar_count, possible.exits.bar)[possible.row[tradable]].tolist()

    chosen: list[int] = []
    number = 0
    while number < len(tradable):
        day, free_from = tradable[number], free_again[number]
        chosen.append(day)
        outcome[(days > day) & (days < free_from)] = SignalOutcome.IGNORED
        number = bisect_left(tradable, free_from, lo=number + 1)
    return np.array(chosen, dtype=int), outcome


def _trade_rows(
    ticker: str,
    bars: pd.DataFrame,
    days: np.ndarray,
    possible: _PossibleTrades,
    strategy: Strategy,
    settings: Settings,
) -> pd.DataFrame:
    """Return the rows of the trades that follow the signals of some days."""
    cost = settings.plans.cost_per_side
    rows = possible.row[days]
    entry, stop, exits = possible.entry[rows], possible.stop[rows], possible.exits
    exit_bar, exit_price = exits.bar[rows], exits.price[rows]
    paid, received = entry * (1 + cost), exit_price * (1 - cost)

    closes = bars["close"].to_numpy(dtype=float)
    holding_end = days + holding_sessions(strategy, settings.plans)
    complete = holding_end < len(bars)
    held_to = np.where(complete, closes[np.minimum(holding_end, len(bars) - 1)], np.nan)
    return pd.DataFrame(
        {
            "ticker": ticker,
            "signal_day": bars.index[days],
            "entry_day": bars.index[days + 1],
            "exit_day": bars.index[exit_bar],
            "entry": entry,
            "stop": stop,
            "target": possible.target[rows],
            "exit": exit_price,
            "reason": [_REASONS[reason] for reason in exits.reason[rows]],
            "sessions": exit_bar - days,
            "return": received / paid - 1,
            "r_multiple": (received - paid) / (entry - stop),
            "holding_return": held_to * (1 - cost) / paid - 1,
        }
    )[TRADE_COLUMNS]
