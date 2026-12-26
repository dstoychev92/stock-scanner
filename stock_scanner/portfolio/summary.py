"""The figures of a position together, and the totals over all of them."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from stock_scanner.portfolio import texts
from stock_scanner.portfolio.benchmark import (
    DatedPrice,
    IndexComparison,
    SplitAdjustedCloses,
    TotalComparison,
    compare_with_index,
    total_comparison,
)
from stock_scanner.portfolio.money import ZERO
from stock_scanner.portfolio.positions import Position, Valuation, value_position


@dataclass(frozen=True)
class PositionFigures:
    """A position, what it is worth and the same money in the index.

    Attributes:
        position: The position.
        valuation: Its value at the current price; None if it is closed or has no price.
        index: The comparison with the index.
    """

    position: Position
    valuation: Valuation | None
    index: IndexComparison

    @property
    def has_no_price(self) -> bool:
        """Whether it is open and its value is not known."""
        return self.position.is_open and self.valuation is None


@dataclass(frozen=True)
class Totals:
    """The whole portfolio.

    Attributes:
        invested: What the shares that are held cost.
        value: What they are worth, without those that have no current price.
        unrealised: The profit or loss of the same shares.
        unrealised_return: The same as a fraction of what these shares cost; None without any.
        realised: The profit or loss of all sales, also those of positions that are still open.
        index: All positions together beside the same money in the index.
        without_price: The tickers whose value is not known.
        left_out: Sentences about what the figures leave out.
        waiting_splits: Sentences about doubtful splits that are not applied: the figures of these
            stocks can be wrong until the user decides.
    """

    invested: Decimal
    value: Decimal
    unrealised: Decimal
    unrealised_return: Decimal | None
    realised: Decimal
    index: TotalComparison
    without_price: tuple[str, ...]
    left_out: tuple[str, ...]
    waiting_splits: tuple[str, ...]


def position_figures(
    position: Position, price: DatedPrice | None, index: SplitAdjustedCloses
) -> PositionFigures:
    """Return the figures of a position at the current price of its stock."""
    if not position.is_open:
        return PositionFigures(
            position, None, compare_with_index(position, position.realised, index)
        )
    valuation = None if price is None else value_position(position, price.price, price.day)
    result = None if valuation is None else position.realised + valuation.unrealised
    return PositionFigures(position, valuation, compare_with_index(position, result, index))


def portfolio_totals(
    entries: Sequence[PositionFigures], broken: Sequence[str], waiting: Mapping[str, int]
) -> Totals:
    """Add up the figures of all positions.

    Args:
        entries: The positions.
        broken: The stocks whose records give no position.
        waiting: How many splits of which stocks wait for a decision.
    """
    held = [entry for entry in entries if entry.position.is_open]
    valued = [entry for entry in held if entry.valuation is not None]
    unrealised = sum((entry.valuation.unrealised for entry in valued), ZERO)
    cost = sum((entry.position.cost_basis for entry in valued), ZERO)
    without_price = tuple(entry.position.ticker for entry in held if entry.has_no_price)
    index = total_comparison((entry.position.ticker, entry.index) for entry in entries)
    return Totals(
        invested=sum((entry.position.cost_basis for entry in held), ZERO),
        value=sum((entry.valuation.value for entry in valued), ZERO),
        unrealised=unrealised,
        unrealised_return=unrealised / cost if valued else None,
        realised=sum((entry.position.realised for entry in entries), ZERO),
        index=index,
        without_price=without_price,
        left_out=tuple(
            texts.left_out_text(what, tickers)
            for what, tickers in (
                ("The current value and the unrealised result leave", without_price),
                ("The index comparison leaves", index.left_out),
                ("All totals leave", broken),
            )
            if tickers
        ),
        waiting_splits=tuple(
            texts.waiting_splits_text(ticker, count) for ticker, count in waiting.items()
        ),
    )
