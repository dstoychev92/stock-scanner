"""The daily scan: rates every stock of an analysed preset on the scan date.

It downloads nothing and stores nothing.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime

import pandas as pd

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.config import Settings, UniverseFilterSettings
from stock_scanner.eligibility import FILTER_TEXTS, failed_filters
from stock_scanner.market_conditions import MarketDay, market_day
from stock_scanner.numeric import plain_value
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.rating import (
    DEFAULT_VARIANT,
    ENTRY,
    TimingVariant,
    best_entry_group,
    buy_rating,
    entry_score,
    timing_contributions,
)
from stock_scanner.signals.engine import DETAIL_COLUMNS

NO_DATA = "no_data"
STALE = "stale"
EXCLUSION_TEXTS = {
    NO_DATA: "No price data",
    STALE: "No price on the scan date",
    **FILTER_TEXTS,
}
EXCLUSION_REASONS = list(EXCLUSION_TEXTS)

# Ratings that differ by less than this are equal; only rounding errors are that small.
_SORT_DECIMALS = 6


@dataclass(frozen=True)
class StockRating:
    """One variant of a stock's rating on the scan date.

    The changes are against `ScanResult.change_sessions` sessions earlier; None if the
    stock had no rating then. `timing_only` means that no quality rating is part of `buy`.
    `contributions` are the points that each part adds to `timing`, by name (a signal
    group or `entry`); None in scans stored before they were recorded. `entry_group` is
    the entry group that counted, None for a variant that does not choose one.
    """

    timing: float
    buy: float
    timing_only: bool
    timing_change: float | None
    buy_change: float | None
    contributions: dict[str, float] | None
    entry_group: str | None


@dataclass(frozen=True)
class ScanRow:
    """One rated stock.

    Attributes:
        ticker: Canonical ticker.
        name: Company name.
        sector: Sector in the member list.
        close: The price at which it traded at the close, without any adjustment.
        ratings: The ratings by variant (`TimingVariant`).
        group_scores: Score per signal group, and `entry`, the best of the entry groups.
        signals: Ids of the active signals.
        details: The values behind the signals (`DETAIL_COLUMNS`); None where unknown.
    """

    ticker: str
    name: str
    sector: str
    close: float
    ratings: dict[str, StockRating]
    group_scores: dict[str, float]
    signals: list[str]
    details: dict[str, float | bool | None]


@dataclass(frozen=True)
class ExcludedStock:
    """A member without a rating, and why.

    `reasons` are names from `EXCLUSION_REASONS`: `no_data` without any bar, `stale` with
    bars but none on the scan date, else the universe filters it fails. `close` is None
    without a bar on the scan date.
    """

    ticker: str
    name: str
    sector: str
    close: float | None
    reasons: list[str]


@dataclass(frozen=True)
class ScanCounts:
    """Totals of a scan. A stock that fails two filters counts under both reasons."""

    members: int
    eligible: int
    excluded_by_reason: dict[str, int]

    @property
    def excluded(self) -> int:
        """Number of members without a rating."""
        return self.members - self.eligible


@dataclass(frozen=True)
class ScanResult:
    """The outcome of one scan.

    `rows` are sorted by the buy rating "all groups", `excluded` by ticker. The rating
    changes in `rows` are against `change_sessions` sessions earlier.
    """

    scan_date: date
    created_at: datetime
    preset: str
    counts: ScanCounts
    market: MarketDay
    change_sessions: int
    rows: list[ScanRow]
    excluded: list[ExcludedStock]

    @property
    def timing_only(self) -> bool:
        """Whether any rating in it lacks a quality rating."""
        return any(rating.timing_only for row in self.rows for rating in row.ratings.values())


def run_scan(analysis: UniverseAnalysis, settings: Settings) -> ScanResult:
    """Rate every stock of an analysed preset on the scan date.

    Args:
        analysis: The analysis of the preset; its `as_of` is the scan date.
        settings: Application settings, the same as those of the analysis.
    """
    members, bars, scan_date = analysis.members, analysis.bars, analysis.as_of
    signals, groups = analysis.signals, analysis.groups

    day = pd.Timestamp(scan_date)
    earlier = _earlier_date(signals.eligible.index, day, settings.scan.change_sessions)
    today = {group: frame.loc[[day]] for group, frame in groups.items()}
    parts = timing_contributions(today, settings.rating.group_weights)
    entry_groups = {TimingVariant.BEST_ENTRY: best_entry_group(today).loc[day]}
    ratings = {
        variant: _ratings_on(
            frame,
            settings,
            day,
            earlier,
            pd.DataFrame({name: points.loc[day] for name, points in parts[variant].items()}),
            entry_groups.get(variant),
        )
        for variant, frame in analysis.timing.items()
    }
    scores = pd.DataFrame(
        {
            **{str(group): frame.loc[day] for group, frame in groups.items()},
            ENTRY: entry_score(groups).loc[day],
        }
    )
    active = pd.DataFrame({signal: frame.loc[day] for signal, frame in signals.active.items()})
    eligible = signals.eligible.loc[day]

    rows, excluded = [], []
    for ticker, member in members.iterrows():
        adjusted = adjusted_bars(bars[ticker]) if ticker in bars else None
        close = (
            float(adjusted.at[day, "raw_close"])
            if adjusted is not None and day in adjusted.index
            else None
        )
        if close is not None and eligible[ticker]:
            details = signals.latest_details.loc[ticker, DETAIL_COLUMNS]
            rows.append(
                ScanRow(
                    ticker=ticker,
                    name=member["name"],
                    sector=member["sector"],
                    close=close,
                    ratings={str(variant): ratings[variant][ticker] for variant in ratings},
                    group_scores=_plain(scores.loc[ticker]),
                    signals=[signal for signal, on in active.loc[ticker].items() if on],
                    details=_plain(details),
                )
            )
            continue
        reasons = _exclusion_reasons(adjusted, scan_date, settings.universe.filters)
        excluded.append(ExcludedStock(ticker, member["name"], member["sector"], close, reasons))

    by_reason = Counter(reason for stock in excluded for reason in stock.reasons)
    return ScanResult(
        scan_date=scan_date,
        created_at=datetime.now(UTC),
        preset=analysis.preset,
        counts=ScanCounts(
            members=len(members),
            eligible=len(rows),
            excluded_by_reason={reason: by_reason[reason] for reason in EXCLUSION_REASONS},
        ),
        market=market_day(analysis.conditions, scan_date, settings.signals),
        change_sessions=settings.scan.change_sessions,
        rows=sort_rows(rows, DEFAULT_VARIANT),
        excluded=sorted(excluded, key=lambda stock: stock.ticker),
    )


def sort_rows(rows: Iterable[ScanRow], variant: TimingVariant) -> list[ScanRow]:
    """Return rows with the highest buy rating of a variant first, ties by ticker."""
    return sorted(
        rows, key=lambda row: (-round(row.ratings[variant].buy, _SORT_DECIMALS), row.ticker)
    )


def rating_ranks(rows: Iterable[ScanRow], variant: TimingVariant) -> dict[str, int]:
    """Return the rank of every stock by the buy rating of a variant, 1 for the highest.

    Equal ratings share the better rank: after two stocks on rank 1 comes rank 3.
    """
    ranks: dict[str, int] = {}
    rank, previous = 0, None
    for position, row in enumerate(sort_rows(rows, variant), start=1):
        rating = round(row.ratings[variant].buy, _SORT_DECIMALS)
        if rating != previous:
            rank, previous = position, rating
        ranks[row.ticker] = rank
    return ranks


def _exclusion_reasons(
    adjusted: pd.DataFrame | None, day: date, filters: UniverseFilterSettings
) -> list[str]:
    if adjusted is None:
        return [NO_DATA]
    if pd.Timestamp(day) not in adjusted.index:
        return [STALE]
    return failed_filters(adjusted, filters, day)


def _earlier_date(dates: pd.Index, day: pd.Timestamp, sessions: int) -> pd.Timestamp | None:
    position = dates.get_loc(day) - sessions
    return dates[position] if position >= 0 else None


def _ratings_on(
    timing: pd.DataFrame,
    settings: Settings,
    day: pd.Timestamp,
    earlier: pd.Timestamp | None,
    contributions: pd.DataFrame,
    entry_groups: pd.Series | None,
) -> dict[str, StockRating]:
    """Return one variant of the rating of every stock that has one on a day.

    `contributions` (tickers x parts) and `entry_groups` (by ticker) are those of the day.
    """
    buy = buy_rating(timing, settings.rating)

    def change(frame: pd.DataFrame, ticker: str) -> float | None:
        if earlier is None:
            return None
        return plain_value(frame.at[day, ticker] - frame.at[earlier, ticker])

    return {
        ticker: StockRating(
            timing=float(timing.at[day, ticker]),
            buy=float(buy.rating.at[day, ticker]),
            timing_only=bool(buy.timing_only.at[day, ticker]),
            timing_change=change(timing, ticker),
            buy_change=change(buy.rating, ticker),
            contributions=_plain(contributions.loc[ticker]),
            entry_group=None if entry_groups is None else entry_groups[ticker],
        )
        for ticker in timing.columns[timing.loc[day].notna()]
    }


def _plain(values: pd.Series) -> dict[str, float | bool | None]:
    return {str(name): plain_value(value) for name, value in values.items()}
