"""One analysis of the universe, shared by everything that needs it.

It loads the cached bars once and computes signals, group scores, the signs part of the
strategy ratings and market conditions for the whole history. The scan reads one day of it, the
backtest all days, so both see exactly the same values. It downloads nothing and stores nothing.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from stock_scanner.config import Settings
from stock_scanner.market_conditions import market_conditions
from stock_scanner.prices.store import PriceStore
from stock_scanner.rating import group_scores, signs_ratings
from stock_scanner.signals.definitions import SignalGroup
from stock_scanner.signals.engine import (
    UniverseSignals,
    compute_universe_signals,
    eligible_returns,
)
from stock_scanner.strategies import Strategy
from stock_scanner.universe import UNIVERSE_DIR, preset_members


class ScanError(Exception):
    """The cache does not hold what a scan needs."""


@dataclass(frozen=True)
class PriceAnalysis:
    """What is computed from the prices of some stocks, for every date in the cache.

    Attributes:
        preset: Name of the preset that the stocks are compared with.
        members: Name and sector by ticker, also of members without any bar.
        as_of: The scan date. The frames may go on after it, with few stocks.
        bars: Bars per ticker as `PriceStore.load_many` returns them.
        benchmark_bars: Bars of the benchmark in the same form.
        signals: All signals; its `latest_details` are those of `as_of`.
        groups: Score per signal group, dates x tickers.
        signs: The signs part of every strategy rating, dates x tickers; NaN where a stock is not
            eligible.
    """

    preset: str
    members: pd.DataFrame
    as_of: date
    bars: Mapping[str, pd.DataFrame]
    benchmark_bars: pd.DataFrame
    signals: UniverseSignals
    groups: Mapping[SignalGroup, pd.DataFrame]
    signs: Mapping[Strategy, pd.DataFrame]


@dataclass(frozen=True)
class UniverseAnalysis(PriceAnalysis):
    """The analysis of a whole preset, which also tells the state of the market.

    Attributes:
        conditions: The market conditions by date.
    """

    conditions: pd.DataFrame


def analyse_universe(
    store: PriceStore,
    settings: Settings,
    preset: str | None = None,
    directory: Path = UNIVERSE_DIR,
) -> UniverseAnalysis:
    """Analyse a preset from the cached prices, as of the newest date they cover well.

    Args:
        store: The price cache.
        settings: Application settings.
        preset: Preset name; the configured one if omitted.
        directory: Folder with the member lists.

    Raises:
        ScanError: If the benchmark is not cached, or no date has enough bars.
    """
    members = preset_members(settings.universe, preset, directory).set_index("ticker")
    # Whole histories: with an earlier end date later splits would be missing.
    return analyse_bars(
        store.load_many(members.index),
        store.load_bars(settings.universe.benchmark),
        store.load_bars(settings.market_conditions.volatility_index),
        settings,
        members=members,
        preset=preset or settings.universe.preset,
    )


def analyse_bars(
    bars: Mapping[str, pd.DataFrame],
    benchmark_bars: pd.DataFrame,
    volatility_bars: pd.DataFrame,
    settings: Settings,
    *,
    members: pd.DataFrame,
    preset: str,
    as_of: date | None = None,
) -> UniverseAnalysis:
    """Analyse bars that are already loaded.

    Args:
        bars: Whole histories per ticker, only of tickers that have any bar.
        benchmark_bars: Bars of the benchmark.
        volatility_bars: Bars of the volatility index.
        settings: Application settings.
        members: Name and sector by ticker.
        preset: Name of the preset.
        as_of: The scan date; the newest date that the bars cover well if omitted.

    Raises:
        ScanError: If there are no benchmark bars, or no date has enough bars.
    """
    if as_of is None:
        as_of = find_scan_date(bars, benchmark_bars, settings.scan.min_date_coverage)
    signals = compute_universe_signals(bars, benchmark_bars, settings, details_until=as_of)
    groups = group_scores(signals.active)
    return UniverseAnalysis(
        preset=preset,
        members=members,
        as_of=as_of,
        bars=bars,
        benchmark_bars=benchmark_bars,
        signals=signals,
        groups=groups,
        signs=signs_ratings(signals.active, signals.eligible, settings.strategies),
        conditions=market_conditions(signals, benchmark_bars, volatility_bars, settings),
    )


def analyse_stock(
    ticker: str,
    bars: pd.DataFrame,
    benchmark_bars: pd.DataFrame,
    peer_bars: Mapping[str, pd.DataFrame],
    settings: Settings,
    *,
    members: pd.DataFrame,
    preset: str,
    peers_on: date,
) -> PriceAnalysis:
    """Analyse one stock as of its newest bar, ranked among the stocks of a preset.

    Only the relative strength needs the other stocks. The stock is ranked on its own date
    among them on that date, or on `peers_on` if that is earlier: their prices may be older.
    That is done for the two days that a scan reads, the newest one and the one that changes are
    measured from. On all other days the relative strength signal is off.

    Args:
        ticker: Canonical ticker.
        bars: The whole history of the stock; not empty.
        benchmark_bars: Bars of the benchmark.
        peer_bars: Bars of the stocks of the preset; the stock itself is ignored among them.
        settings: Application settings.
        members: Name and sector of the stock by its ticker.
        preset: Name of the preset.
        peers_on: The newest date on which the preset is covered well.
    """
    newest = len(bars) - 1
    positions = {newest, max(newest - settings.scan.change_sessions, 0)}
    days = [bars.index[position] for position in sorted(positions)]
    others = {name: frame for name, frame in peer_bars.items() if name != ticker}
    peers = eligible_returns(
        others, [min(day, pd.Timestamp(peers_on)) for day in days], settings
    ).set_axis(days)
    signals = compute_universe_signals({ticker: bars}, benchmark_bars, settings, peers=peers)
    groups = group_scores(signals.active)
    return PriceAnalysis(
        preset=preset,
        members=members,
        as_of=bars.index[-1].date(),
        bars={ticker: bars},
        benchmark_bars=benchmark_bars,
        signals=signals,
        groups=groups,
        signs=signs_ratings(signals.active, signals.eligible, settings.strategies),
    )


def find_scan_date(
    bars_by_ticker: Mapping[str, pd.DataFrame], benchmark_bars: pd.DataFrame, min_coverage: float
) -> date:
    """Return the newest date with a benchmark bar and bars for enough of the tickers.

    The provider publishes the newest session for a few tickers first, so the newest
    date in the cache may cover almost nothing.

    Args:
        bars_by_ticker: Bars of every ticker that has any.
        benchmark_bars: Bars of the benchmark.
        min_coverage: Share of the tickers that must have a bar on the date.

    Raises:
        ScanError: If there is no such date.
    """
    if benchmark_bars.empty:
        raise ScanError("the benchmark is not in the price cache")
    if not bars_by_ticker:
        raise ScanError("no stock of the preset is in the price cache")
    counts = Counter(day for bars in bars_by_ticker.values() for day in bars.index)
    for day in benchmark_bars.index[::-1]:
        if counts[day] / len(bars_by_ticker) >= min_coverage:
            return day.date()
    raise ScanError(f"no date has bars for {min_coverage:.0%} of the stocks and the benchmark")
