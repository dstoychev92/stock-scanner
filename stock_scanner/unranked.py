"""Rates the stocks that are in a scan only because the user holds them.

A held stock is always rated: also outside the scanned list, and also if it fails the universe
filters. Each is analysed on its own, with the list as a reference that it does not alter, so no
rating, rank or statistic of another stock depends on what the user holds.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import NamedTuple

import pandas as pd

from stock_scanner.analysis import Peers, PriceAnalysis, UniverseAnalysis, analyse_stock
from stock_scanner.company.identity import StockIdentity
from stock_scanner.config import Settings
from stock_scanner.eligibility import FILTER_NAMES
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.scan import (
    ExcludedStock,
    ScanResult,
    ScanRow,
    Unranked,
    exclusion_reasons,
    rate_stocks,
    sort_rows,
)
from stock_scanner.strategies import DEFAULT_ORDER


@dataclass(frozen=True)
class OutsideStock:
    """A held stock outside the scanned list, with its whole cached history; it can be empty."""

    ticker: str
    identity: StockIdentity
    bars: pd.DataFrame


class UnrankedStocks(NamedTuple):
    """A scan with its unranked stocks.

    Attributes:
        scan: The scan. A member that fails only filters is no longer among its excluded stocks.
            Its counts are unchanged.
        analyses: The price analyses of those that pass all filters, by which the model of the
            chance of gain can rate them: it was fitted to such stocks only.
    """

    scan: ScanResult
    analyses: tuple[PriceAnalysis, ...]


def add_unranked(
    scan: ScanResult,
    analysis: UniverseAnalysis,
    held: Collection[str],
    outside: Sequence[OutsideStock],
    settings: Settings,
) -> UnrankedStocks:
    """Rate the signs of the held stocks that a scan does not rank, on its date.

    A stock without a bar on that date cannot be rated: a member stays excluded, one outside the
    list becomes an excluded stock.

    Args:
        scan: The result of `run_scan`.
        analysis: The analysis that it comes from.
        held: The tickers of the held stocks.
        outside: Those of them that are not in the scanned list.
        settings: Application settings, the same as those of the analysis.
    """
    rate = _Rater(analysis, settings)
    rows: list[ScanRow] = []
    analyses: list[PriceAnalysis] = []
    excluded: list[ExcludedStock] = []
    for stock in scan.excluded:
        if stock.ticker not in held or not set(stock.reasons) <= set(FILTER_NAMES):
            excluded.append(stock)
            continue
        member = analysis.members.loc[stock.ticker]
        row, _ = rate.stock(stock.ticker, member, analysis.bars[stock.ticker])
        rows.append(replace(row, unranked=Unranked(False, stock.reasons)))
    for entry in outside:
        ticker, identity = entry.ticker, entry.identity
        adjusted = None if entry.bars.empty else adjusted_bars(entry.bars)
        reasons = exclusion_reasons(adjusted, scan.scan_date, settings.universe.filters)
        if not set(reasons) <= set(FILTER_NAMES):
            excluded.append(
                ExcludedStock(ticker, identity.name, identity.sector, None, reasons, True)
            )
            continue
        names = {"name": identity.name, "sector": identity.sector}
        row, own = rate.stock(ticker, names, entry.bars)
        rows.append(replace(row, unranked=Unranked(True, reasons)))
        if not reasons:
            analyses.append(own)
    return UnrankedStocks(
        replace(
            scan,
            excluded=sorted(excluded, key=lambda stock: stock.ticker),
            unranked=sort_rows(rows, DEFAULT_ORDER),
        ),
        tuple(analyses),
    )


class _Rater:
    """Rates single stocks on the date of an analysis, whatever filters they fail."""

    def __init__(self, analysis: UniverseAnalysis, settings: Settings) -> None:
        self._analysis = analysis
        self._settings = settings
        self._peers = Peers(analysis.bars, settings)

    def stock(
        self, ticker: str, names: Mapping[str, str], bars: pd.DataFrame
    ) -> tuple[ScanRow, PriceAnalysis]:
        """Return a stock with its ratings, and its analysis. It must have a bar on the date."""
        analysis = self._analysis
        own = analyse_stock(
            ticker,
            bars,
            analysis.benchmark_bars,
            self._peers,
            self._settings,
            members=pd.DataFrame(
                {"name": [names["name"]], "sector": [names["sector"]]}, index=[ticker]
            ),
            preset=analysis.preset,
            peers_on=analysis.as_of,
            as_of=analysis.as_of,
            ignore_filters=True,
        )
        [[row], _] = rate_stocks(own, self._settings)
        return row, own
