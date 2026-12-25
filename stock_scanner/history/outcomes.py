"""What the price did after a scan date: the rules. Reads and stores nothing.

The return is measured from the close of the scan date to the close a number of sessions of the
exchange later, on prices adjusted for splits and dividends like those of the backtest. Unlike
there, it starts at the close and not at the next open, because an outlook is about the close.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

import numpy as np
import pandas as pd

from stock_scanner.explain.schema import Direction
from stock_scanner.numeric import relative_change, without_rounding_errors


class OutcomeState(StrEnum):
    """Whether the return is known, or never will be."""

    KNOWN = "known"
    UNAVAILABLE = "unavailable"


class UnavailableReason(StrEnum):
    """Why a return will never be known."""

    NO_START_PRICE = "no_start_price"
    PRICES_ENDED = "prices_ended"
    NO_END_PRICE = "no_end_price"


@dataclass(frozen=True)
class DueOutcome:
    """An outcome that is not stored yet, and the session at whose close it is decided."""

    ticker: str
    scan_date: date
    horizon: int
    target_date: date


@dataclass(frozen=True)
class Outcome:
    """What the price of a stock did after a scan date. It is final once it is stored.

    Attributes:
        ticker: Canonical ticker.
        scan_date: The day that the return starts from.
        horizon: Sessions from that day to the end.
        target_date: The session at the end.
        state: Whether the return is known.
        start_close: The adjusted close of the scan date; None if the return is not known.
        end_close: The adjusted close of the target session, adjusted as of the same moment.
        return_percent: The return between them in percent.
        reason: Why there is none; None if it is known.
        filled_at: When this was found out.
    """

    ticker: str
    scan_date: date
    horizon: int
    target_date: date
    state: OutcomeState
    start_close: float | None
    end_close: float | None
    return_percent: float | None
    reason: UnavailableReason | None
    filled_at: datetime


def close_return(start: float | np.ndarray, end: float | np.ndarray) -> float | np.ndarray:
    """Return the return between two adjusted closes, or two arrays of them, in percent."""
    return 100 * relative_change(start, end)


def is_gain(return_percent: float | np.ndarray) -> bool | np.ndarray:
    """Return whether a return is a gain. One of exactly zero is none, an unknown one neither."""
    return without_rounding_errors(return_percent) > 0


def find_outcome(
    due: DueOutcome, closes: pd.Series, moment: datetime, *, give_up: bool
) -> Outcome | None:
    """Return the outcome if the prices decide it; None while it has to wait.

    Args:
        due: What to look for.
        closes: The adjusted closes of the stock (`adjusted_bars`), by date.
        moment: The current time.
        give_up: Whether a missing price is not expected any more.
    """
    start, end = (closes.get(pd.Timestamp(day)) for day in (due.scan_date, due.target_date))
    if start is not None and end is not None:
        change = close_return(float(start), float(end))
        return _outcome(due, OutcomeState.KNOWN, moment, (float(start), float(end), change), None)
    if not give_up:
        return None
    if start is None:
        reason = UnavailableReason.NO_START_PRICE
    elif closes.index[-1] < pd.Timestamp(due.target_date):
        reason = UnavailableReason.PRICES_ENDED
    else:
        reason = UnavailableReason.NO_END_PRICE
    return _outcome(due, OutcomeState.UNAVAILABLE, moment, (None, None, None), reason)


def direction_came_true(direction: Direction, return_percent: float) -> bool:
    """Return whether the price went in a direction.

    A return of exactly zero is neither above nor below, so no direction came true.
    """
    return bool(is_gain(return_percent if direction == Direction.ABOVE else -return_percent))


def _outcome(
    due: DueOutcome,
    state: OutcomeState,
    moment: datetime,
    values: tuple[float | None, float | None, float | None],
    reason: UnavailableReason | None,
) -> Outcome:
    return Outcome(
        due.ticker, due.scan_date, due.horizon, due.target_date, state, *values, reason, moment
    )
