"""Stock splits: what a transaction from before a split is in today's shares.

The price cache dates a split by the first session that trades at the new price: the close of that
day is a price of the new shares (see `prices/adjust.py`). So a transaction of the day of the split
itself was made in new shares and stays as it is; only earlier ones are adjusted.

The price source also reports spin-offs as splits: it lowers the old prices although nobody got
more shares. So only ratios that companies split by are applied by themselves. Any other is
doubtful and waits for the user, who can also overrule the default of a plain one.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from math import prod

import pandas as pd

from stock_scanner.config import PortfolioSettings
from stock_scanner.portfolio.transactions import Transaction

# The cache holds 1 for 3 as 0.333333333333333.
_EQUAL = 1e-9


@dataclass(frozen=True)
class Split:
    """A split.

    Attributes:
        day: The first session in new shares.
        ratio: New shares for one old one: 4 for a 4-for-1 split, 1/5 for a reverse one of 1 for 5.
        is_plain: Whether it is a ratio that companies split by. Any other is doubtful.
        decision: Whether the user wants it applied; None as long as the user has not said.
    """

    day: date
    ratio: Fraction
    is_plain: bool
    decision: bool | None = None

    @property
    def is_applied(self) -> bool:
        """Whether transactions before it are turned into new shares."""
        return self.is_plain if self.decision is None else self.decision

    @property
    def is_waiting(self) -> bool:
        """Whether it is doubtful and the user has not decided yet."""
        return not self.is_plain and self.decision is None


@dataclass(frozen=True)
class AdjustedTransaction:
    """A transaction in today's shares.

    Attributes:
        transaction: As it was typed.
        shares: Its number of shares after all later splits that are applied.
        price: Its price per share after them.
        splits: All later splits, oldest first, also those that are not applied.
    """

    transaction: Transaction
    shares: Decimal
    price: Decimal
    splits: tuple[Split, ...]

    @property
    def factor(self) -> Fraction:
        """How many of today's shares one share of the day of the transaction is."""
        return factor(self.splits)


def splits_in(
    bars: pd.DataFrame, settings: PortfolioSettings, decisions: Mapping[date, bool]
) -> tuple[Split, ...]:
    """Return the splits in the cached bars of a stock, oldest first.

    Args:
        bars: Bars as `PriceStore.load_bars` returns them.
        settings: Which ratios are plain.
        decisions: What the user decided, by the day of the split.
    """
    ratios = bars["split_ratio"][bars["split_ratio"] > 0]
    return tuple(
        _split(day.date(), float(ratio), settings, decisions.get(day.date()))
        for day, ratio in ratios.items()
    )


def bars_in_own_shares(bars: pd.DataFrame, splits: Sequence[Split]) -> pd.DataFrame:
    """Return cached bars as if the source had not known the splits that are not applied.

    The source has divided all prices before a split by its ratio. A price that was paid can only
    be compared with them if the same splits are in both. `adj_close` stays: for the fully adjusted
    prices, what a spin-off takes from the price is then like a dividend.

    Args:
        bars: Bars as `PriceStore.load_bars` returns them.
        splits: All known splits of the stock.
    """
    ignored = [split for split in splits if not split.is_applied]
    if not ignored:
        return bars
    undone = bars.copy()
    undone["volume"] = undone["volume"].astype(float)
    for split in ignored:
        before = undone.index < pd.Timestamp(split.day)
        undone.loc[before, ["open", "high", "low", "close"]] *= float(split.ratio)
        undone.loc[before, "volume"] /= float(split.ratio)
        undone.loc[pd.Timestamp(split.day), "split_ratio"] = 0.0
    return undone


def later_splits(splits: Sequence[Split], day: date) -> tuple[Split, ...]:
    """Return the splits after a day, applied or not."""
    return tuple(split for split in splits if split.day > day)


def factor(splits: Sequence[Split]) -> Fraction:
    """Return what those of some splits that are applied make of one share together."""
    return prod((split.ratio for split in splits if split.is_applied), start=Fraction(1))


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


def _split(day: date, ratio: float, settings: PortfolioSettings, decision: bool | None) -> Split:
    # The smaller number is the second one of a split, and the first one of a reverse split.
    smaller = settings.max_plain_smaller
    if ratio >= 1:
        simple = Fraction(ratio).limit_denominator(smaller)
    else:
        simple = 1 / Fraction(1 / ratio).limit_denominator(smaller)
    if abs(float(simple) - ratio) >= _EQUAL:
        return Split(day, Fraction(repr(ratio)), is_plain=False, decision=decision)
    larger = max(simple.numerator, simple.denominator)
    return Split(day, simple, is_plain=larger <= settings.max_plain_larger, decision=decision)
