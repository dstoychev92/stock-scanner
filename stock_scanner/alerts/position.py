"""What the rules know about one open position, as of the date of a scan and never later."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import pandas as pd

from stock_scanner.assessment import Assessment
from stock_scanner.config import Settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.portfolio.plan_status import (
    LevelStatus,
    PlanStatus,
    level_status,
    plan_status,
    traded_prices,
)
from stock_scanner.portfolio.positions import Movement, Position
from stock_scanner.portfolio.snapshot import PurchaseSnapshot
from stock_scanner.portfolio.view import CachedStock
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.scan import NextEarnings
from stock_scanner.signals.engine import SignalFrame, compute_signals
from stock_scanner.strategies import Strategy


@dataclass(frozen=True)
class ScanView:
    """What the scans and the written texts say about a held stock.

    Attributes:
        scan_date: The date of the newest scan.
        ratings: The rating by strategy, news included, by scan date up to the newest. A date on
            which the stock was not rated is missing.
        warnings: The active warning signs by scan date; a date on which they were not known is
            missing.
        assessment: The newest text about the stock for the newest scan; None without one.
        earnings: Its next report.
    """

    scan_date: date
    ratings: Mapping[date, Mapping[Strategy, float]]
    warnings: Mapping[date, Sequence[str]]
    assessment: Assessment | None = None
    earnings: NextEarnings | None = None


@dataclass(frozen=True)
class PositionFacts:
    """An open position with everything that a rule can ask for.

    Attributes:
        ticker: The stock.
        opened_on: The date of the first purchase.
        purchase: The newest purchase.
        snapshot: What was stored with it.
        scans: What the scans say.
        bars: The bars up to the scan date, adjusted for splits and dividends like those of the
            signals.
        signals: The signs of these bars that need no other stock.
        traded: The traded prices up to the scan date in the user's own shares, to compare with
            what was paid.
        closes: The closes up to the scan date, adjusted for splits only.
        index_closes: The same of the benchmark.
        level: Where the invalidation level of the purchase stands; None without one.
        plan: Where the plan of the purchase stands; None if it follows none.
        calendar: The sessions of the exchange.
    """

    ticker: str
    opened_on: date
    purchase: Movement
    snapshot: PurchaseSnapshot
    scans: ScanView
    bars: pd.DataFrame
    signals: SignalFrame
    traded: pd.DataFrame
    closes: pd.Series
    index_closes: pd.Series
    level: LevelStatus | None
    plan: PlanStatus | None
    calendar: MarketCalendar

    @property
    def scan_date(self) -> date:
        """The day that everything is as of."""
        return self.scans.scan_date

    @property
    def has_price(self) -> bool:
        """Whether the stock has a bar on the scan date."""
        return pd.Timestamp(self.scan_date) in self.bars.index


def position_facts(
    position: Position,
    snapshots: Mapping[int, PurchaseSnapshot],
    stock: CachedStock,
    index_closes: pd.Series,
    scans: ScanView,
    calendar: MarketCalendar,
    settings: Settings,
) -> PositionFacts:
    """Compute what the rules need from what is stored.

    The histories are adjusted as a whole and cut off afterwards, because a split after the scan
    date is in the older prices.

    Args:
        position: An open position.
        snapshots: Those of its purchases, by the id of the purchase.
        stock: The cached prices of the stock.
        index_closes: The closes of the benchmark, adjusted for splits only.
        scans: What the scans say.
        calendar: The sessions of the exchange.
        settings: Application settings.
    """
    until = scans.scan_date
    newest = pd.Timestamp(until)
    bars = adjusted_bars(stock.source_bars).loc[:newest]
    purchase = position.purchases[-1]
    snapshot = snapshots[purchase.transaction.id]
    plan = None
    if snapshot.strategy is not None:
        plan = plan_status(snapshot.strategy, purchase.entry, stock.bars, until, settings)
    return PositionFacts(
        ticker=position.ticker,
        opened_on=position.opened_on,
        purchase=purchase,
        snapshot=snapshot,
        scans=scans,
        bars=bars,
        signals=compute_signals(bars, settings),
        traded=traded_prices(stock.bars.loc[:newest], settings),
        closes=stock.closes.closes.loc[:newest],
        index_closes=index_closes.loc[:newest],
        level=level_status(purchase.entry, snapshot, stock.bars, stock.splits, until, settings),
        plan=plan,
        calendar=calendar,
    )
