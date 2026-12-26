"""Builders for the tests of the portfolio. All purchases and sales are invented."""

from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal

import pandas as pd

from stock_scanner.config import Settings
from stock_scanner.portfolio.record import RecordedTransaction, record_transaction
from stock_scanner.portfolio.transactions import Transaction, TransactionForm, TransactionKind
from stock_scanner.prices.store import PriceStore
from stock_scanner.strategies import Strategy
from tests.helpers import make_bars

BUY, SELL = TransactionKind
D = Decimal

# At noon, so that it is the same day in every time zone that a test may run in.
SATURDAY_NOON = datetime(2024, 6, 15, 12, 0, tzinfo=UTC)


def typed(
    number: int,
    kind: TransactionKind,
    day: str,
    shares: str,
    price: str,
    fees: str = "0",
    ticker: str = "ABC",
) -> Transaction:
    """A stored transaction."""
    return Transaction(
        id=number,
        ticker=ticker,
        kind=kind,
        day=date.fromisoformat(day),
        price=D(price),
        shares=D(shares),
        fees=D(fees),
        note="",
        created_at=SATURDAY_NOON,
        changed_at=SATURDAY_NOON,
    )


def filled_form(
    day: str, price: str, shares: str | None = None, fees: str = "0", amount: str | None = None
) -> TransactionForm:
    """A form as the user fills it in."""
    return TransactionForm(
        day=date.fromisoformat(day),
        price=D(price),
        shares=None if shares is None else D(shares),
        amount=None if amount is None else D(amount),
        fees=D(fees),
    )


def cache(
    settings: Settings,
    ticker: str,
    closes: Mapping[str, float],
    splits: Mapping[str, float] | None = None,
) -> None:
    """Put the bars of a ticker into the price cache; the closes are in today's shares."""
    cache_bars(settings, ticker, make_bars(closes, split_ratio=splits or {}))


def cache_bars(settings: Settings, ticker: str, bars: pd.DataFrame) -> None:
    """Put whole bars into the price cache."""
    with closing(PriceStore(settings.storage.price_db)) as prices:
        prices.replace_history(ticker, bars, bars.index[0].date())


def record(
    settings: Settings,
    ticker: str,
    kind: TransactionKind,
    form: TransactionForm,
    strategy: Strategy | None = None,
    moment: datetime = SATURDAY_NOON,
) -> RecordedTransaction:
    """Record a purchase or a sale; the member list is that of the test."""
    folder = settings.storage.app_db.parent.parent
    return record_transaction(
        ticker, kind, form, settings, moment, strategy=strategy, directory=folder
    )
