"""Stock splits: what a transaction from before a split is in today's shares.

The price cache dates a split by the first session that trades at the new price: the close of that
day is a price of the new shares (see `prices/adjust.py`). So a transaction of the day of the split
itself was made in new shares and stays as it is; only earlier ones are adjusted.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from math import prod

import pandas as pd

from stock_scanner.portfolio.transactions import Transaction

# The cache holds 1 for 3 as 0.333333333333333.
_EQUAL = 1e-9


@dataclass(frozen=True)
class Split:
    """A split.

    Attributes:
        day: The first session in new shares.
        ratio: New shares for one old one: 4 for a 4-for-1 split, 1/5 for a reverse one of 1 for 5.
        is_plain: Whether it is a ratio that companies split by. Others, such as 1.061, can be a
            spin-off: the price source then lowers the old prices although nobody got more shares.
    """

    day: date
    ratio: Fraction
    is_plain: bool


@dataclass(frozen=True)
class AdjustedTransaction:
    """A transaction in today's shares.

    Attributes:
        transaction: As it was typed.
        shares: Its number of shares after all later splits.
        price: Its price per share after them.
        splits: Those splits, oldest first.
    """

    transaction: Transaction
    shares: Decimal
    price: Decimal
    splits: tuple[Split, ...]

    @property
    def factor(self) -> Fraction:
        """How many of today's shares one share of the day of the transaction is."""
        return factor(self.splits)


def splits_in(bars: pd.DataFrame, max_plain: int) -> tuple[Split, ...]:
    """Return the splits in the cached bars of a stock, oldest first.

    Args:
        bars: Bars as `PriceStore.load_bars` returns them.
        max_plain: The largest second number of a plain split (`[portfolio] max_plain_split`).
    """
    ratios = bars["split_ratio"][bars["split_ratio"] > 0]
    return tuple(_split(day.date(), float(ratio), max_plain) for day, ratio in ratios.items())


def later_splits(splits: Sequence[Split], day: date) -> tuple[Split, ...]:
    """Return the splits after a day: those that change what was a share on it."""
    return tuple(split for split in splits if split.day > day)


def factor(splits: Sequence[Split]) -> Fraction:
    """Return what some splits make of one share together."""
    return prod((split.ratio for split in splits), start=Fraction(1))


def adjust_for_splits(transaction: Transaction, splits: Sequence[Split]) -> AdjustedTransaction:
    """Return a transaction in today's shares. The money that changed hands stays the same.

    Args:
        transaction: The transaction as it is stored.
        splits: All known splits of the stock.
    """
    later = later_splits(splits, transaction.day)
    ratio = factor(later)
    return AdjustedTransaction(
        transaction,
        shares=transaction.shares * ratio.numerator / ratio.denominator,
        price=transaction.price * ratio.denominator / ratio.numerator,
        splits=later,
    )


def _split(day: date, ratio: float, max_plain: int) -> Split:
    # The larger number of a reverse split is its second one.
    if ratio >= 1:
        plain = Fraction(ratio).limit_denominator(max_plain)
    else:
        plain = 1 / Fraction(1 / ratio).limit_denominator(max_plain)
    if abs(float(plain) - ratio) < _EQUAL:
        return Split(day, plain, is_plain=True)
    return Split(day, Fraction(repr(ratio)), is_plain=False)
