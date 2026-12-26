"""One purchase or sale as the user typed it, and what can be typed."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from stock_scanner.config import PortfolioSettings
from stock_scanner.portfolio import texts
from stock_scanner.portfolio.money import ZERO


class TransactionKind(StrEnum):
    """What the user did. Purchases of a day count before its sales."""

    BUY = "buy"
    SELL = "sell"


class TransactionError(Exception):
    """A transaction cannot be recorded, changed or deleted. The message is for the user.

    It never says a number of shares or an amount.
    """


@dataclass(frozen=True, kw_only=True)
class TransactionForm:
    """What the user fills in. Exactly one of `shares` and `amount` is given.

    Attributes:
        day: The date of the purchase or sale.
        price: The price per share that was really paid or received.
        shares: The number of shares.
        amount: The money for the shares, without the fees.
        fees: What the broker took.
        note: Any text.
    """

    day: date
    price: Decimal
    shares: Decimal | None = None
    amount: Decimal | None = None
    fees: Decimal = ZERO
    note: str = ""


@dataclass(frozen=True, kw_only=True)
class TransactionDraft:
    """A valid transaction that is not stored yet. Its numbers are those of its day.

    Splits after the day are never written into it; `splits.py` applies them when it is read.
    """

    ticker: str
    kind: TransactionKind
    day: date
    price: Decimal
    shares: Decimal
    fees: Decimal
    note: str

    @property
    def money(self) -> Decimal:
        """What was paid with the fees, or received after them."""
        value = self.shares * self.price
        return value + self.fees if self.kind is TransactionKind.BUY else value - self.fees


@dataclass(frozen=True, kw_only=True)
class Transaction(TransactionDraft):
    """A stored transaction. Ids grow with time and are never used twice."""

    id: int
    created_at: datetime
    changed_at: datetime


def shares_for(amount: Decimal, price: Decimal, decimals: int) -> Decimal:
    """Return how many shares an amount of money buys, rounded to a number of decimals."""
    return (amount / price).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)


def make_draft(
    ticker: str,
    kind: TransactionKind,
    form: TransactionForm,
    today: date,
    settings: PortfolioSettings,
) -> TransactionDraft:
    """Return the transaction that a filled-in form describes.

    Args:
        ticker: Canonical ticker.
        kind: Purchase or sale.
        form: What the user typed.
        today: Today's date where the user is.
        settings: How large and how precise the numbers can be.

    Raises:
        TransactionError: If something in the form cannot be right.
    """
    if form.day > today:
        raise TransactionError(texts.FUTURE_TEXT)
    _check(form.price, texts.PRICE_FIELD, settings.price_decimals, settings.max_number)
    _check(form.fees, texts.FEES_FIELD, settings.price_decimals, settings.max_number, zero=True)
    if (form.shares is None) == (form.amount is None):
        raise TransactionError(texts.SHARES_OR_AMOUNT_TEXT)
    if form.shares is not None:
        shares = form.shares
    else:
        _check(form.amount, texts.AMOUNT_FIELD, settings.price_decimals, settings.max_number)
        shares = shares_for(form.amount, form.price, settings.share_decimals)
        if not shares:
            raise TransactionError(texts.SMALL_AMOUNT_TEXT)
    _check(shares, texts.SHARES_FIELD, settings.share_decimals, settings.max_number)
    return TransactionDraft(
        ticker=ticker,
        kind=kind,
        day=form.day,
        price=form.price,
        shares=shares,
        fees=form.fees,
        note=form.note.strip(),
    )


def _check(value: Decimal, field: str, decimals: int, largest: int, *, zero: bool = False) -> None:
    """Refuse a number that is no amount, too small, too large or too precise."""
    if not value.is_finite():
        raise TransactionError(texts.no_number_text(field))
    if value < 0 or (value == 0 and not zero):
        raise TransactionError(texts.too_small_text(field, zero=zero))
    if value > largest:
        raise TransactionError(texts.too_large_text(field))
    if value != value.quantize(Decimal(1).scaleb(-decimals)):
        raise TransactionError(texts.too_precise_text(field, decimals))
