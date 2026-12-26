"""Which stocks the user holds, and since when: all that the rest of the app is told.

The daily run, the texts of an AI model and the marks on the screens get nothing else from the
portfolio: no number of shares, no price, no amount of money and no position that they are in.
"""

from collections import defaultdict
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date

from stock_scanner.config import Settings
from stock_scanner.portfolio.positions import OversoldError, build_positions
from stock_scanner.portfolio.record import known_splits
from stock_scanner.portfolio.transactions import Transaction
from stock_scanner.storage.portfolio_store import PortfolioStore


@dataclass(frozen=True)
class HeldStocks:
    """The stocks with an open position.

    Attributes:
        since: The date of the first purchase of the open position, by ticker, in the order of the
            tickers.
        broken: Stocks whose records do not add up. Whether they are held is not known, so they
            are not treated as held.
    """

    since: Mapping[str, date] = field(default_factory=dict)
    broken: tuple[str, ...] = ()


def held_stocks(settings: Settings) -> HeldStocks:
    """Return the stocks that the user holds now. Creates no file if nothing was ever recorded."""
    if not settings.storage.portfolio_db.exists():
        return HeldStocks()
    by_ticker: dict[str, list[Transaction]] = defaultdict(list)
    since: dict[str, date] = {}
    broken = []
    with closing(PortfolioStore(settings.storage.portfolio_db)) as store:
        for transaction in store.transactions():
            by_ticker[transaction.ticker].append(transaction)
        for ticker, own in sorted(by_ticker.items()):
            splits = known_splits(store, ticker, settings)
            try:
                newest = build_positions(ticker, own, splits, settings.portfolio.share_decimals)[-1]
            except OversoldError:
                broken.append(ticker)
                continue
            if newest.is_open:
                since[ticker] = newest.opened_on
    return HeldStocks(since, tuple(broken))
