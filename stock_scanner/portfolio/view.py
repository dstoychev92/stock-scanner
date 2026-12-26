"""The portfolio as it is shown. Downloads and stores nothing.

The positions come from the records, the prices from the cache and the ratings from the newest scan.
"""

from collections import defaultdict
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd

from stock_scanner.config import Settings
from stock_scanner.portfolio import texts
from stock_scanner.portfolio.benchmark import DatedPrice, SplitAdjustedCloses
from stock_scanner.portfolio.money import ZERO, rounded_decimal
from stock_scanner.portfolio.plan_status import LevelStatus, PlanStatus, level_status, plan_status
from stock_scanner.portfolio.positions import Movement, OversoldError, Position, build_positions
from stock_scanner.portfolio.record import known_ticker, local_day
from stock_scanner.portfolio.snapshot import PurchaseSnapshot, ShownRating, scanned_stock
from stock_scanner.portfolio.splits import (
    AdjustedTransaction,
    Split,
    adjust_for_splits,
    bars_in_own_shares,
    splits_in,
)
from stock_scanner.portfolio.summary import (
    PositionFigures,
    Totals,
    portfolio_totals,
    position_figures,
)
from stock_scanner.portfolio.transactions import Transaction
from stock_scanner.prices.store import PriceStore
from stock_scanner.storage.portfolio_store import PortfolioStore
from stock_scanner.strategies import Strategy
from stock_scanner.universe import UNIVERSE_DIR


@dataclass(frozen=True)
class PurchaseView:
    """A purchase, what the app showed then, and where its levels stand.

    Attributes:
        movement: The purchase.
        snapshot: What was stored with it.
        plan: The plan of the strategy that the user named; None if none was.
        level: The invalidation level that was stored; None without one.
    """

    movement: Movement
    snapshot: PurchaseSnapshot
    plan: PlanStatus | None
    level: LevelStatus | None


@dataclass(frozen=True)
class RatingsNow:
    """The strategy ratings of a stock in the newest scan; `ratings` is empty if it has none."""

    scan_date: date | None
    ratings: dict[Strategy, ShownRating]
    best_strategy: Strategy | None


@dataclass(frozen=True)
class PositionView:
    """A position with everything that is shown about it.

    Attributes:
        figures: Its shares, money and index comparison.
        name: The company name in the newest scan; the ticker without one.
        days_held: Calendar days from the first purchase to today, or to the last sale.
        purchases: Its purchases.
        ratings_now: The ratings of today; None if it is closed.
        notices: Sentences about splits to decide on and missing prices. What each split is, is in
            `Position.splits`.
    """

    figures: PositionFigures
    name: str
    days_held: int
    purchases: tuple[PurchaseView, ...]
    ratings_now: RatingsNow | None
    notices: tuple[str, ...]

    @property
    def position(self) -> Position:
        """The position itself."""
        return self.figures.position


@dataclass(frozen=True)
class BrokenHistory:
    """A stock whose records give no position, why, and what to correct: a record or a split."""

    ticker: str
    problem: str
    transactions: tuple[AdjustedTransaction, ...]

    @property
    def splits(self) -> tuple[Split, ...]:
        """The splits after its first transaction, applied or not."""
        return self.transactions[0].splits

    @property
    def waiting_splits(self) -> tuple[Split, ...]:
        """Those that the user has to decide on."""
        return tuple(split for split in self.splits if split.is_waiting)


@dataclass(frozen=True)
class PortfolioView:
    """The whole portfolio on a day.

    Attributes:
        today: The date where the user is.
        positions: All positions, the one that was opened last first.
        broken: Stocks whose records do not add up; no figure includes them.
        totals: The totals.
    """

    today: date
    positions: tuple[PositionView, ...]
    broken: tuple[BrokenHistory, ...]
    totals: Totals

    @property
    def open_positions(self) -> tuple[PositionView, ...]:
        """The positions with shares."""
        return tuple(entry for entry in self.positions if entry.position.is_open)

    @property
    def closed_positions(self) -> tuple[PositionView, ...]:
        """The positions that were sold completely."""
        return tuple(entry for entry in self.positions if not entry.position.is_open)


@dataclass(frozen=True)
class Prefill:
    """What the forms for a purchase and a sale start with.

    Attributes:
        ticker: Canonical ticker.
        name: The company name in the newest scan; the ticker without one.
        today: The date where the user is.
        price: The newest cached close; None without one.
        best_strategy: The strategy that fits the stock best; None if none does, or it is not rated.
        shares_held: The shares that are held now, with as many decimals as can be typed;
            None if the records do not add up.
    """

    ticker: str
    name: str
    today: date
    price: DatedPrice | None
    best_strategy: Strategy | None
    shares_held: Decimal | None


@dataclass(frozen=True)
class CachedStock:
    """The cached prices of a stock, and what is read from them.

    `bars` know only the splits that are applied. `closes` are those of the cache, without a jump.
    `source_bars` are the bars of the cache as they are, from which the signals are computed.
    """

    ticker: str
    source_bars: pd.DataFrame
    bars: pd.DataFrame
    splits: tuple[Split, ...]
    closes: SplitAdjustedCloses


def load_portfolio(settings: Settings, moment: datetime) -> PortfolioView:
    """Return all positions and the totals at a moment."""
    with (
        closing(PortfolioStore(settings.storage.portfolio_db)) as store,
        closing(PriceStore(settings.storage.price_db)) as prices,
    ):
        transactions, snapshots = store.transactions(), store.snapshots()
        return _Loader(settings, prices, store, local_day(moment)).portfolio(
            transactions, snapshots
        )


def load_stock(ticker: str, settings: Settings, moment: datetime) -> PortfolioView:
    """Return only the positions of one stock, as `load_portfolio` does."""
    with (
        closing(PortfolioStore(settings.storage.portfolio_db)) as store,
        closing(PriceStore(settings.storage.price_db)) as prices,
    ):
        transactions, snapshots = store.transactions(ticker), store.snapshots(ticker)
        return _Loader(settings, prices, store, local_day(moment)).portfolio(
            transactions, snapshots
        )


def load_position(position_id: int, settings: Settings, moment: datetime) -> PositionView | None:
    """Return the position whose first purchase has an id; None if there is none."""
    with closing(PortfolioStore(settings.storage.portfolio_db)) as store:
        first = store.transaction(position_id)
    if first is None:
        return None
    positions = load_stock(first.ticker, settings, moment).positions
    return next((entry for entry in positions if entry.position.id == position_id), None)


def load_adjusted_transactions(settings: Settings) -> list[AdjustedTransaction]:
    """Return every transaction as typed and in today's shares, oldest first."""
    with (
        closing(PortfolioStore(settings.storage.portfolio_db)) as store,
        closing(PriceStore(settings.storage.price_db)) as prices,
    ):
        transactions = store.transactions()
        splits = {
            ticker: read_stock(ticker, prices, store, settings).splits
            for ticker in {transaction.ticker for transaction in transactions}
        }
    return [adjust_for_splits(entry, splits[entry.ticker]) for entry in transactions]


def load_prefill(
    ticker: str, settings: Settings, moment: datetime, directory: Path = UNIVERSE_DIR
) -> Prefill:
    """Return what the forms for a stock start with.

    Raises:
        UnknownStockError: If the ticker cannot be recorded.
    """
    name = known_ticker(ticker, settings, directory)
    today = local_day(moment)
    with (
        closing(PortfolioStore(settings.storage.portfolio_db)) as store,
        closing(PriceStore(settings.storage.price_db)) as prices,
    ):
        stock = read_stock(name, prices, store, settings)
        transactions = store.transactions(name)
    held: Decimal | None
    try:
        positions = build_positions(
            name, transactions, stock.splits, settings.portfolio.share_decimals
        )
        # A split can leave more decimals than a sale can be typed with.
        held = (
            rounded_decimal(positions[-1].shares, settings.portfolio.share_decimals)
            if positions
            else ZERO
        )
    except OversoldError:
        held = None
    found = scanned_stock(name, settings)
    best = None if found.row is None else found.row.best_strategy
    return Prefill(
        ticker=name,
        name=name if found.stock is None else found.stock.name,
        today=today,
        price=stock.closes.latest,
        best_strategy=None if best is None else Strategy(best),
        shares_held=held,
    )


def read_stock(
    ticker: str, prices: PriceStore, store: PortfolioStore, settings: Settings
) -> CachedStock:
    """Read the cached prices of a ticker; they can be none."""
    own = settings.portfolio
    bars = prices.load_bars(ticker)
    # The column `close` is adjusted for splits only. After its last day there is no split, so the
    # newest one is the price that was traded (`raw_close` of `adjusted_bars`).
    closes = SplitAdjustedCloses(ticker, bars["close"], own.cached_price_digits)
    splits = splits_in(bars, own, store.split_decisions(ticker))
    return CachedStock(ticker, bars, bars_in_own_shares(bars, splits), splits, closes)


class _Loader:
    """Puts positions together; what they share is read once."""

    def __init__(
        self, settings: Settings, prices: PriceStore, store: PortfolioStore, today: date
    ) -> None:
        self._settings = settings
        self._prices = prices
        self._store = store
        self._today = today

    def portfolio(
        self, transactions: Iterable[Transaction], snapshots: dict[int, PurchaseSnapshot]
    ) -> PortfolioView:
        """Return the positions that some transactions make, and their totals."""
        by_ticker: dict[str, list[Transaction]] = defaultdict(list)
        for transaction in transactions:
            by_ticker[transaction.ticker].append(transaction)
        benchmark = self._settings.universe.benchmark
        index = read_stock(benchmark, self._prices, self._store, self._settings).closes
        positions, broken = [], []
        for ticker, own in by_ticker.items():
            stock = read_stock(ticker, self._prices, self._store, self._settings)
            try:
                found = build_positions(
                    ticker, own, stock.splits, self._settings.portfolio.share_decimals
                )
            except OversoldError as error:
                text = texts.broken_history_text(ticker, error.day)
                adjusted = tuple(adjust_for_splits(entry, stock.splits) for entry in own)
                broken.append(BrokenHistory(ticker, text, adjusted))
                continue
            positions += self._views(found, stock, index, snapshots)
        positions.sort(key=lambda entry: (entry.position.opened_on, entry.position.id))
        return PortfolioView(
            today=self._today,
            positions=tuple(reversed(positions)),
            broken=tuple(broken),
            totals=portfolio_totals(
                [entry.figures for entry in positions],
                [entry.ticker for entry in broken],
                _waiting_splits([*(entry.position for entry in positions), *broken]),
            ),
        )

    def _views(
        self,
        positions: Iterable[Position],
        stock: CachedStock,
        index: SplitAdjustedCloses,
        snapshots: dict[int, PurchaseSnapshot],
    ) -> list[PositionView]:
        found = scanned_stock(stock.ticker, self._settings)
        best = None if found.row is None else found.row.best_strategy
        now = RatingsNow(
            None if found.run is None else found.run.scan_date,
            found.ratings,
            None if best is None else Strategy(best),
        )
        return [
            PositionView(
                figures=position_figures(position, stock.closes.latest, index),
                name=stock.ticker if found.stock is None else found.stock.name,
                days_held=position.days_held(self._today),
                purchases=tuple(
                    self._purchase(entry, snapshots[entry.transaction.id], position, stock)
                    for entry in position.purchases
                ),
                ratings_now=now if position.is_open else None,
                notices=tuple(_notices(position, stock)),
            )
            for position in positions
        ]

    def _purchase(
        self, movement: Movement, snapshot: PurchaseSnapshot, position: Position, stock: CachedStock
    ) -> PurchaseView:
        settings, until = self._settings, position.closed_on
        return PurchaseView(
            movement=movement,
            snapshot=snapshot,
            plan=None
            if snapshot.strategy is None
            else plan_status(snapshot.strategy, movement.entry, stock.bars, until, settings),
            level=level_status(movement.entry, snapshot, stock.bars, stock.splits, until, settings),
        )


def _waiting_splits(entries: Iterable[Position | BrokenHistory]) -> dict[str, int]:
    """Return how many splits of each stock wait for a decision; two positions can share one."""
    waiting: dict[str, set[Split]] = defaultdict(set)
    for entry in entries:
        waiting[entry.ticker].update(entry.waiting_splits)
    return {ticker: len(splits) for ticker, splits in sorted(waiting.items()) if splits}


def _notices(position: Position, stock: CachedStock) -> list[str]:
    """Return what to know about the shares and prices of a position."""
    if stock.bars.empty:
        return [texts.NO_PRICE_TEXT]
    waiting = len(position.waiting_splits)
    notices = [texts.waiting_splits_text(position.ticker, waiting)] if waiting else []
    first_day = stock.bars.index[0].date()
    if position.opened_on < first_day:
        notices.append(texts.early_purchase_text(first_day))
    return notices
