"""The plans of one stock on demand, and the newest stored test of the plans.

Reads the price cache and the stored scan and backtest; downloads and stores nothing.
"""

from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime

from stock_scanner.config import Settings
from stock_scanner.plans.backtest import PlanBacktest, trading_bars
from stock_scanner.plans.plan import Plan, make_plans
from stock_scanner.plans.texts import no_bars_text, no_plan_tests_text, old_prices_text
from stock_scanner.prices.store import PriceStore
from stock_scanner.rating import fits
from stock_scanner.storage.app_store import AppStore, no_backtest_text, no_scan_text
from stock_scanner.storage.plan_store import PlanStore
from stock_scanner.strategies import Strategy


class PlanError(Exception):
    """There are no plans to show; the message says why, in plain words."""


@dataclass(frozen=True)
class StockPlan:
    """The plan of a stock for one strategy.

    Attributes:
        plan: The plan.
        rating: The rating of the stock for the strategy in the newest scan; None without one.
        fits: Whether the strategy fitted the stock in that scan; None without a rating.
    """

    plan: Plan
    rating: float | None
    fits: bool | None


@dataclass(frozen=True)
class StockPlans:
    """The plans of one stock as of the newest stored scan.

    Attributes:
        ticker: Canonical ticker.
        scan_date: The date of the scan. No later price is used.
        plans: One entry per strategy.
        old_prices: The warning that the last price is from before the scan date; None if not.
    """

    ticker: str
    scan_date: date
    plans: Mapping[Strategy, StockPlan]
    old_prices: str | None


@dataclass(frozen=True)
class PlanTests:
    """The test of the plans that is stored with the newest backtest.

    Attributes:
        created_at: When the backtest was made.
        tests: The test by strategy.
    """

    created_at: datetime
    tests: Mapping[Strategy, PlanBacktest]


def stock_plans(ticker: str, settings: Settings) -> StockPlans:
    """Return the plans of a stock after the close of the date of the newest scan.

    Args:
        ticker: Canonical ticker of any stock with cached prices, also one without a rating.
        settings: Application settings.

    Raises:
        PlanError: If there is no scan yet, or no price of the stock up to its date.
    """
    with closing(AppStore(settings.storage.app_db)) as store:
        run = store.find_run()
        if run is None:
            raise PlanError(no_scan_text(store))
        ratings = store.stock_ratings(run.id, ticker)
    with closing(PriceStore(settings.storage.price_db)) as prices:
        cached = prices.load_bars(ticker)
    bars = trading_bars({ticker: cached}, run.scan_date)[ticker]
    if bars.empty:
        raise PlanError(no_bars_text(ticker, run.scan_date))
    last_day = bars.index[-1].date()
    entries = {}
    for strategy, plan in make_plans(bars, settings).items():
        rating = ratings[strategy].rating if strategy in ratings else None
        fitting = None if rating is None else fits(rating, run.min_rating)
        entries[strategy] = StockPlan(plan, rating, fitting)
    is_old = last_day < run.scan_date
    return StockPlans(
        ticker=ticker,
        scan_date=run.scan_date,
        plans=entries,
        old_prices=old_prices_text(ticker, last_day, run.scan_date) if is_old else None,
    )


def newest_plan_tests(settings: Settings) -> PlanTests:
    """Return the test of the plans that is stored with the newest backtest.

    Raises:
        PlanError: If there is no backtest, or if the newest one has no test of the plans.
    """
    with closing(AppStore(settings.storage.app_db)) as store:
        run = store.newest_backtest_run()
        if run is None:
            raise PlanError(no_backtest_text(store))
    with closing(PlanStore(settings.storage.app_db)) as plans:
        tests = plans.tests_of(run.id)
    if not tests:
        raise PlanError(no_plan_tests_text(run.as_of))
    return PlanTests(run.created_at, tests)
