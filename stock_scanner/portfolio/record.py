"""Records, changes and deletes purchases and sales, and refuses what cannot be right.

Log messages name the stock and the number of the transaction, never shares or money.
"""

import logging
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from stock_scanner.config import Settings
from stock_scanner.portfolio import texts
from stock_scanner.portfolio.positions import OversoldError, build_positions
from stock_scanner.portfolio.snapshot import PurchaseSnapshot, take_snapshot
from stock_scanner.portfolio.splits import (
    AdjustedTransaction,
    Split,
    adjust_for_splits,
    splits_in,
)
from stock_scanner.portfolio.transactions import (
    Transaction,
    TransactionError,
    TransactionForm,
    TransactionKind,
    make_draft,
)
from stock_scanner.prices.store import PriceStore
from stock_scanner.storage.portfolio_store import PortfolioStore
from stock_scanner.strategies import Strategy
from stock_scanner.universe import UNIVERSE_DIR, canonical_ticker, find_member

logger = logging.getLogger(__name__)


class UnknownStockError(TransactionError):
    """The app knows neither a price nor a member list entry of the ticker."""


class UnknownTransactionError(TransactionError):
    """There is no transaction with this id."""


@dataclass(frozen=True)
class RecordedTransaction:
    """A stored transaction with the known splits after it, and the snapshot of a purchase."""

    entry: AdjustedTransaction
    snapshot: PurchaseSnapshot | None


def local_day(moment: datetime) -> date:
    """Return the date of a moment where the user is: the one that "today" means on the form."""
    return moment.astimezone().date()


def known_ticker(ticker: str, settings: Settings, directory: Path = UNIVERSE_DIR) -> str:
    """Return the canonical form of a ticker that can be recorded.

    That is one with cached prices or in a member list. A check on demand caches the prices of any
    other stock.

    Raises:
        UnknownStockError: If it is neither.
    """
    name = canonical_ticker(ticker)
    if not name:
        raise UnknownStockError(texts.NO_TICKER_TEXT)
    with closing(PriceStore(settings.storage.price_db)) as prices:
        is_cached = prices.has_bars(name)
    if not is_cached and find_member(settings.universe, name, directory) is None:
        raise UnknownStockError(texts.unknown_ticker_text(name))
    return name


def record_transaction(
    ticker: str,
    kind: TransactionKind,
    form: TransactionForm,
    settings: Settings,
    moment: datetime,
    *,
    strategy: Strategy | None = None,
    directory: Path = UNIVERSE_DIR,
) -> RecordedTransaction:
    """Store a purchase with a snapshot of what the app shows now, or a sale.

    Args:
        ticker: The stock, in any spelling that `canonical_ticker` knows.
        kind: Purchase or sale.
        form: What the user typed.
        settings: Application settings.
        moment: The current time.
        strategy: The strategy that the user bought for; None for none, and for a sale.
        directory: Folder with the member lists.

    Raises:
        TransactionError: If it cannot be right. `OversoldError` if more would be sold than held.
    """
    name = known_ticker(ticker, settings, directory)
    if strategy is not None and kind is TransactionKind.SELL:
        raise TransactionError(texts.STRATEGY_OF_SALE_TEXT)
    draft = make_draft(name, kind, form, local_day(moment), settings.portfolio)
    is_purchase = kind is TransactionKind.BUY
    snapshot = take_snapshot(name, strategy, settings, moment) if is_purchase else None
    splits = _splits(name, settings)
    with closing(PortfolioStore(settings.storage.portfolio_db)) as store, store.alone():
        transaction_id = store.add(draft, moment, snapshot)
        if not is_purchase:
            build_positions(
                name, store.transactions(name), splits, settings.portfolio.share_decimals
            )
        stored = _find(store, transaction_id)
    logger.info("recorded transaction %d: %s of %s", transaction_id, kind, name)
    return RecordedTransaction(adjust_for_splits(stored, splits), snapshot)


def change_transaction(
    transaction_id: int, form: TransactionForm, settings: Settings, moment: datetime
) -> RecordedTransaction:
    """Correct what was typed in. Ticker, kind and the snapshot of a purchase stay as they are.

    Raises:
        TransactionError: If it cannot be right. `UnknownTransactionError` if it is not stored,
            `OversoldError` if more would be sold than held on some day.
    """

    def change(store: PortfolioStore, old: Transaction) -> None:
        draft = make_draft(old.ticker, old.kind, form, local_day(moment), settings.portfolio)
        store.change(transaction_id, draft, moment)

    with closing(PortfolioStore(settings.storage.portfolio_db)) as store, store.alone():
        old = _find(store, transaction_id)
        splits = _splits(old.ticker, settings)
        _change_history(store, old, change, splits, settings)
        stored = _find(store, transaction_id)
        snapshot = store.snapshots(old.ticker).get(transaction_id)
    logger.info("changed transaction %d of %s", transaction_id, old.ticker)
    return RecordedTransaction(adjust_for_splits(stored, splits), snapshot)


def delete_transaction(transaction_id: int, settings: Settings) -> Transaction:
    """Delete a transaction, with the snapshot of a purchase, and return what it was.

    Raises:
        TransactionError: `UnknownTransactionError` if it is not stored, `OversoldError` if a later
            sale needs it.
    """
    with closing(PortfolioStore(settings.storage.portfolio_db)) as store, store.alone():
        old = _find(store, transaction_id)
        splits = _splits(old.ticker, settings)
        _change_history(store, old, lambda own, _: own.delete(transaction_id), splits, settings)
    logger.info("deleted transaction %d of %s", transaction_id, old.ticker)
    return old


def _change_history(
    store: PortfolioStore,
    old: Transaction,
    change: Callable[[PortfolioStore, Transaction], None],
    splits: Sequence[Split],
    settings: Settings,
) -> None:
    """Make a change and refuse it if a sale is then larger than what was held.

    A history that is broken already, by a split that became known later, can be changed freely:
    else it could only be repaired in one step.
    """
    decimals = settings.portfolio.share_decimals
    try:
        build_positions(old.ticker, store.transactions(old.ticker), splits, decimals)
        was_whole = True
    except OversoldError:
        was_whole = False
    change(store, old)
    if was_whole:
        build_positions(old.ticker, store.transactions(old.ticker), splits, decimals)


def _find(store: PortfolioStore, transaction_id: int) -> Transaction:
    found = store.transaction(transaction_id)
    if found is None:
        raise UnknownTransactionError(texts.unknown_transaction_text(transaction_id))
    return found


def _splits(ticker: str, settings: Settings) -> tuple[Split, ...]:
    with closing(PriceStore(settings.storage.price_db)) as prices:
        return splits_in(prices.load_bars(ticker), settings.portfolio.max_plain_split)
