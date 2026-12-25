"""The same money in the index: what it would have become on the dates of a position.

Every purchase buys units of the benchmark for what it cost, fees included, at the close of its
day. Every sale sells the same part of the units as it sold of the shares, at the close of its day.
The closes are adjusted for splits but not for dividends, because the dividends of the stock are not
counted either.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pandas as pd

from stock_scanner.portfolio import texts
from stock_scanner.portfolio.money import ZERO, cached_price
from stock_scanner.portfolio.positions import Position


@dataclass(frozen=True)
class DatedPrice:
    """A close and its session."""

    price: Decimal
    day: date


@dataclass(frozen=True)
class SplitAdjustedCloses:
    """The cached closes of one ticker in today's shares, not adjusted for dividends.

    Attributes:
        ticker: Canonical ticker.
        closes: The column `close` of the cached bars, which is just that.
        digits: How many digits of a cached price count.
    """

    ticker: str
    closes: pd.Series
    digits: int

    def on(self, day: date) -> DatedPrice | None:
        """Return the close of a day, or the last one before it; None if there is none."""
        return self._at(int(self.closes.index.searchsorted(pd.Timestamp(day), side="right")) - 1)

    @property
    def latest(self) -> DatedPrice | None:
        """The newest close; None without any."""
        return self._at(len(self.closes) - 1)

    def _at(self, position: int) -> DatedPrice | None:
        if position < 0:
            return None
        price = cached_price(float(self.closes.iloc[position]), self.digits)
        return DatedPrice(price, self.closes.index[position].date())


@dataclass(frozen=True)
class IndexFigures:
    """What the index version of some purchases and sales did.

    Attributes:
        paid_in: What the purchases cost: the same as for the stock.
        paid_out: What the sales of units brought.
        value: What the units that are left are worth.
    """

    paid_in: Decimal
    paid_out: Decimal
    value: Decimal

    @property
    def result(self) -> Decimal:
        """The profit or loss."""
        return self.value + self.paid_out - self.paid_in

    @property
    def result_return(self) -> Decimal:
        """The same as a fraction of what was paid in."""
        return self.result / self.paid_in


@dataclass(frozen=True)
class IndexComparison:
    """A position beside the same money in the index.

    Attributes:
        figures: The index version; None if a price that it needs is missing.
        plain_return: The return of the index from the first purchase to the last sale, or to its
            newest close if the position is open; a fraction.
        until: The date of the last price that was used.
        difference: The result of the position less that of the index version; positive if the
            stock did better. None if one of them is not known.
        problem: Why something is missing, as a sentence; None if nothing is.
    """

    figures: IndexFigures | None = None
    plain_return: Decimal | None = None
    until: date | None = None
    difference: Decimal | None = None
    problem: str | None = None


@dataclass(frozen=True)
class TotalComparison:
    """All positions together beside the same money in the index.

    Attributes:
        figures: The sums over the positions whose comparison is known; None if there is none.
        difference: The sum of the differences; None likewise.
        left_out: The tickers of the positions that are not in the sums.
    """

    figures: IndexFigures | None
    difference: Decimal | None
    left_out: tuple[str, ...]


def compare_with_index(
    position: Position, result: Decimal | None, index: SplitAdjustedCloses
) -> IndexComparison:
    """Compare a position with the same money in the index.

    Args:
        position: The position.
        result: Its whole profit or loss, realised and unrealised; None if it is not known.
        index: The closes of the benchmark.
    """
    units = paid_out = ZERO
    for movement in position.movements:
        close = index.on(movement.transaction.day)
        if close is None:
            text = texts.no_index_price_text(index.ticker, movement.transaction.day)
            return IndexComparison(problem=text)
        if movement.sold_share is None:
            units += movement.transaction.money / close.price
        else:
            sold = units * movement.sold_share
            units, paid_out = units - sold, paid_out + sold * close.price
    # The first purchase has a price, so there are closes.
    start = index.on(position.opened_on)
    end = index.latest if position.is_open else index.on(position.changed_on)
    assert start is not None and end is not None
    figures = IndexFigures(position.total_cost, paid_out, units * end.price)
    return IndexComparison(
        figures=figures,
        plain_return=end.price / start.price - 1,
        until=end.day,
        difference=None if result is None else result - figures.result,
        problem=texts.NO_RESULT_TEXT if result is None else None,
    )


def total_comparison(comparisons: Iterable[tuple[str, IndexComparison]]) -> TotalComparison:
    """Add up the comparisons of some positions, given with their tickers."""
    known, left_out = [], []
    for ticker, comparison in comparisons:
        if comparison.figures is None or comparison.difference is None:
            left_out.append(ticker)
        else:
            known.append((comparison.figures, comparison.difference))
    if not known:
        return TotalComparison(None, None, tuple(dict.fromkeys(left_out)))
    figures = IndexFigures(
        paid_in=sum((entry.paid_in for entry, _ in known), ZERO),
        paid_out=sum((entry.paid_out for entry, _ in known), ZERO),
        value=sum((entry.value for entry, _ in known), ZERO),
    )
    difference = sum((entry for _, entry in known), ZERO)
    return TotalComparison(figures, difference, tuple(dict.fromkeys(left_out)))
