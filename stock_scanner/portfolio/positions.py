"""Positions by the average cost method, as pure functions on the transactions of one stock.

A purchase adds its price and its fees to the cost of the position. A sale takes shares out at the
average cost of a share, which stays what it was. Its result is what was received after fees less
that cost. All numbers of shares are today's: see `splits.py`.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from stock_scanner.portfolio import texts
from stock_scanner.portfolio.money import ZERO
from stock_scanner.portfolio.splits import AdjustedTransaction, Split, adjust_for_splits
from stock_scanner.portfolio.transactions import Transaction, TransactionError, TransactionKind


class OversoldError(TransactionError):
    """More shares are sold than are held on a day."""

    def __init__(self, ticker: str, day: date, waiting: int = 0) -> None:
        """Say which stock and which day; the numbers of shares are left out on purpose.

        `waiting` is how many doubtful splits of the shares held on that day are not applied.
        """
        super().__init__(texts.oversold_text(ticker, day, waiting))
        self.day = day


@dataclass(frozen=True)
class Movement:
    """A transaction and what it did to its position.

    Attributes:
        entry: The transaction in today's shares.
        shares: The shares of the position after it.
        cost: What these cost.
        sold_cost: What the shares that were sold cost; None for a purchase.
        sold_share: Which part of the position was sold, 1 for all of it; None for a purchase.
    """

    entry: AdjustedTransaction
    shares: Decimal
    cost: Decimal
    sold_cost: Decimal | None = None
    sold_share: Decimal | None = None

    @property
    def transaction(self) -> Transaction:
        """The transaction as it was typed."""
        return self.entry.transaction

    @property
    def average_cost(self) -> Decimal | None:
        """What a share of the position costs on average after it; None without shares."""
        return self.cost / self.shares if self.shares else None

    @property
    def realised(self) -> Decimal | None:
        """The profit or loss of a sale; None for a purchase."""
        return None if self.sold_cost is None else self.transaction.money - self.sold_cost


@dataclass(frozen=True)
class Position:
    """All transactions of a stock from the first purchase until no share is left."""

    ticker: str
    movements: tuple[Movement, ...]

    @property
    def id(self) -> int:
        """The id of its first purchase."""
        return self.movements[0].transaction.id

    @property
    def purchases(self) -> tuple[Movement, ...]:
        """The movements that are purchases."""
        return tuple(entry for entry in self.movements if entry.sold_cost is None)

    @property
    def sales(self) -> tuple[Movement, ...]:
        """The movements that are sales."""
        return tuple(entry for entry in self.movements if entry.sold_cost is not None)

    @property
    def shares(self) -> Decimal:
        """The shares that are held; 0 if it is closed."""
        return self.movements[-1].shares

    @property
    def cost_basis(self) -> Decimal:
        """What the shares that are held cost, fees included."""
        return self.movements[-1].cost

    @property
    def average_cost(self) -> Decimal | None:
        """What a share that is held cost on average; None if it is closed."""
        return self.movements[-1].average_cost

    @property
    def is_open(self) -> bool:
        """Whether shares are held."""
        return self.shares > 0

    @property
    def opened_on(self) -> date:
        """The date of the first purchase."""
        return self.movements[0].transaction.day

    @property
    def changed_on(self) -> date:
        """The date of the last purchase or sale."""
        return self.movements[-1].transaction.day

    @property
    def closed_on(self) -> date | None:
        """The date of the sale that ended it; None if it is open."""
        return None if self.is_open else self.changed_on

    @property
    def splits(self) -> tuple[Split, ...]:
        """All splits after its first purchase, applied or not, oldest first."""
        return self.movements[0].entry.splits

    @property
    def waiting_splits(self) -> tuple[Split, ...]:
        """The splits that the user has to decide on: a later one changes no closed position."""
        end = self.closed_on or date.max
        return tuple(split for split in self.splits if split.is_waiting and split.day <= end)

    @property
    def total_cost(self) -> Decimal:
        """What all purchases cost together."""
        return sum((entry.transaction.money for entry in self.purchases), ZERO)

    @property
    def total_proceeds(self) -> Decimal:
        """What all sales brought together."""
        return sum((entry.transaction.money for entry in self.sales), ZERO)

    @property
    def sold_cost(self) -> Decimal:
        """What the shares that were sold cost."""
        return sum((entry.sold_cost for entry in self.sales), ZERO)

    @property
    def realised(self) -> Decimal:
        """The profit or loss of all its sales; 0 without one."""
        return self.total_proceeds - self.sold_cost

    @property
    def realised_return(self) -> Decimal | None:
        """The same as a fraction of what the sold shares cost; None without a sale."""
        return self.realised / self.sold_cost if self.sales else None

    def days_held(self, today: date) -> int:
        """Return the calendar days from the first purchase to the end, or to today if open."""
        return ((self.closed_on or today) - self.opened_on).days


@dataclass(frozen=True)
class Valuation:
    """What an open position is worth at a price.

    Attributes:
        price: The last known price.
        day: The date of that price.
        value: The value of the shares.
        unrealised: The value less what the shares cost.
        unrealised_return: The same as a fraction of that cost.
    """

    price: Decimal
    day: date
    value: Decimal
    unrealised: Decimal
    unrealised_return: Decimal


def value_position(position: Position, price: Decimal, day: date) -> Valuation:
    """Return what an open position is worth at the price of a day."""
    value = position.shares * price
    unrealised = value - position.cost_basis
    return Valuation(price, day, value, unrealised, unrealised / position.cost_basis)


def build_positions(
    ticker: str, transactions: Iterable[Transaction], splits: Sequence[Split], share_decimals: int
) -> list[Position]:
    """Return the positions of one stock, oldest first; only the last one can be open.

    Args:
        ticker: Canonical ticker.
        transactions: All its transactions, in any order. Those of one day count in the order
            purchases, sales, then by id.
        splits: All known splits of the stock.
        share_decimals: The decimals that a number of shares can have (`[portfolio]
            share_decimals`). What is left after a sale is no share if it is not more than half of
            the last decimal, in shares of the day of the sale.

    Raises:
        OversoldError: If a sale is larger than what is held on its day.
    """
    half = Decimal(5).scaleb(-share_decimals - 1)
    positions, movements = [], []
    shares = cost = ZERO
    for transaction in sorted(transactions, key=_order):
        entry = adjust_for_splits(transaction, splits)
        if transaction.kind is TransactionKind.BUY:
            shares, cost = shares + entry.shares, cost + transaction.money
            movements.append(Movement(entry, shares, cost))
            continue
        tolerance = half * entry.factor.numerator / entry.factor.denominator
        left = shares - entry.shares
        if not movements or left < -tolerance:
            before = {
                split
                for movement in movements
                for split in movement.entry.splits
                if split.is_waiting and split.day <= transaction.day
            }
            raise OversoldError(ticker, transaction.day, len(before))
        if left <= tolerance:
            movements.append(Movement(entry, ZERO, ZERO, sold_cost=cost, sold_share=Decimal(1)))
            positions.append(Position(ticker, tuple(movements)))
            movements, shares, cost = [], ZERO, ZERO
            continue
        sold_cost = cost * entry.shares / shares
        sold_share = entry.shares / shares
        shares, cost = left, cost - sold_cost
        movements.append(Movement(entry, shares, cost, sold_cost, sold_share))
    if movements:
        positions.append(Position(ticker, tuple(movements)))
    return positions


def _order(transaction: Transaction) -> tuple[date, bool, int]:
    return transaction.day, transaction.kind is TransactionKind.SELL, transaction.id
