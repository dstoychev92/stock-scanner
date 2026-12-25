"""The daily scan: rates every stock of an analysed preset on the scan date.

`run_scan` reads the timing ratings from the price analysis, `rate_scan` combines them with
company quality. The second step needs no prices, so it can be repeated when new company
figures arrive. Nothing here downloads or stores anything.
"""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime

import pandas as pd

from stock_scanner.analysis import PriceAnalysis, UniverseAnalysis
from stock_scanner.chance.score import StockChance
from stock_scanner.config import RatingSettings, Settings, UniverseFilterSettings
from stock_scanner.eligibility import FILTER_TEXTS, failed_filters
from stock_scanner.market_conditions import MarketDay, market_day
from stock_scanner.numeric import plain_value
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.quality import DatedQuality, QualityForScan
from stock_scanner.rating import (
    DEFAULT_ORDER,
    ENTRY,
    ListOrder,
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

# The rows of the frames that buy ratings are computed in.
_TODAY, _CHANGE = "today", "change"


@dataclass(frozen=True)
class StockRating:
    """One variant of a stock's rating on the scan date.

    The changes are against `ScanResult.change_sessions` sessions earlier; None if the
    stock had no rating then. `timing_only` means that no quality rating is part of `buy`.
    `contributions` are the points that each part adds to `timing`, by name (a signal
    group or `entry`); None in scans stored before they were recorded. `entry_group` is
    the entry group that counted, None for a variant that does not choose one.
    `timing_points` and `quality_points` are what the timing and the quality rating add to
    `buy`; the second is None if the rating is timing-only, and both are in scans stored
    before they were recorded.
    """

    timing: float
    buy: float
    timing_only: bool
    timing_change: float | None
    buy_change: float | None
    contributions: dict[str, float] | None
    entry_group: str | None
    timing_points: float | None = None
    quality_points: float | None = None


@dataclass(frozen=True)
class NextEarnings:
    """The next earnings report of a stock after the scan date.

    Attributes:
        date: Its date; None if none is known, which does not mean that there is none.
        sessions: Sessions from the scan date to it: 1 for the next session.
        soon: The flag `EARN`: it is at most `[scan] earnings_sessions` away.
    """

    date: date | None
    sessions: int | None
    soon: bool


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
        quality: The company quality; None without figures recent enough to be used.
        earnings: The next earnings report; None in scans stored before it was recorded.
        timing_only_reason: Why there is no quality rating, as a sentence; None if there is
            one, and in scans stored before it was recorded.
        chance: The chance of gain; None if there was no model, and in scans stored before it
            was recorded.
    """

    ticker: str
    name: str
    sector: str
    close: float
    ratings: dict[str, StockRating]
    group_scores: dict[str, float]
    signals: list[str]
    details: dict[str, float | bool | None]
    quality: DatedQuality | None = None
    earnings: NextEarnings | None = None
    timing_only_reason: str | None = None
    chance: StockChance | None = None

    @property
    def timing_only(self) -> bool:
        """Whether its buy ratings lack a quality rating."""
        return any(rating.timing_only for rating in self.ratings.values())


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

    `rows` are sorted by the default order (`sort_rows`), `excluded` by ticker. The rating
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
    def timing_only_count(self) -> int:
        """Number of rated stocks without a quality rating."""
        return sum(row.timing_only for row in self.rows)

    @property
    def timing_only(self) -> bool:
        """Whether no stock in it has a quality rating."""
        return self.timing_only_count == len(self.rows)


def run_scan(analysis: UniverseAnalysis, settings: Settings) -> ScanResult:
    """Rate the timing of every stock of an analysed preset on the scan date.

    The buy ratings are timing-only; `rate_scan` adds company quality.

    Args:
        analysis: The analysis of the preset; its `as_of` is the scan date.
        settings: Application settings, the same as those of the analysis.
    """
    rows, excluded = rate_stocks(analysis, settings)
    by_reason = Counter(reason for stock in excluded for reason in stock.reasons)
    return ScanResult(
        scan_date=analysis.as_of,
        created_at=datetime.now(UTC),
        preset=analysis.preset,
        counts=ScanCounts(
            members=len(analysis.members),
            eligible=len(rows),
            excluded_by_reason={reason: by_reason[reason] for reason in EXCLUSION_REASONS},
        ),
        market=market_day(analysis.conditions, analysis.as_of, settings.signals),
        change_sessions=settings.scan.change_sessions,
        rows=sort_rows(rows, DEFAULT_ORDER),
        excluded=sorted(excluded, key=lambda stock: stock.ticker),
    )


def rate_stocks(
    analysis: PriceAnalysis, settings: Settings
) -> tuple[list[ScanRow], list[ExcludedStock]]:
    """Rate the timing of the analysed stocks on the scan date, in the order of the members.

    Returns:
        The rated stocks, with timing-only buy ratings, and those without a rating.
    """
    members, bars, scan_date = analysis.members, analysis.bars, analysis.as_of
    signals, groups = analysis.signals, analysis.groups

    day = pd.Timestamp(scan_date)
    earlier = _earlier_day(analysis, settings.scan.change_sessions)
    today = {group: frame.loc[[day]] for group, frame in groups.items()}
    parts = timing_contributions(today, settings.rating.group_weights)
    entry_groups = {TimingVariant.BEST_ENTRY: best_entry_group(today).loc[day]}
    ratings = {
        variant: _ratings_on(
            frame,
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
    return rows, excluded


def rate_scan(
    scan: ScanResult, quality: QualityForScan, settings: RatingSettings, moment: datetime
) -> ScanResult:
    """Return a scan with buy ratings made of its timing ratings and company quality.

    Only the timing values of the scan are used, so it may have been rated before.

    Args:
        scan: The result of `run_scan`, or of an earlier call.
        quality: The quality ratings as of `moment`.
        settings: The weights of timing and quality.
        moment: The time of this rating.
    """
    ratings = {
        variant: _buy_ratings(scan.rows, variant, quality, settings) for variant in TimingVariant
    }
    rows = [
        replace(
            row,
            ratings={str(variant): ratings[variant][row.ticker] for variant in ratings},
            quality=quality.current.get(row.ticker),
            timing_only_reason=quality.reasons.get(row.ticker),
        )
        for row in scan.rows
    ]
    return replace(scan, created_at=moment, rows=sort_rows(rows, DEFAULT_ORDER))


def with_chances(scan: ScanResult, chances: Mapping[str, StockChance]) -> ScanResult:
    """Return a scan with the chance of gain of its stocks, in the default order.

    Args:
        scan: The scan. A chance that it has already is replaced.
        chances: By ticker. A stock that is not in it has none.
    """
    rows = [replace(row, chance=chances.get(row.ticker)) for row in scan.rows]
    return replace(scan, rows=sort_rows(rows, DEFAULT_ORDER))


def with_earnings(scan: ScanResult, earnings: Mapping[str, NextEarnings]) -> ScanResult:
    """Return a scan with the next earnings report of every stock. No rating changes."""
    return replace(scan, rows=[replace(row, earnings=earnings[row.ticker]) for row in scan.rows])


def change_date(analysis: PriceAnalysis, settings: Settings) -> date | None:
    """Return the date that the changes of a scan are measured from; None if it is too early."""
    earlier = _earlier_day(analysis, settings.scan.change_sessions)
    return None if earlier is None else earlier.date()


def sort_rows(rows: Iterable[ScanRow], order: ListOrder | TimingVariant) -> list[ScanRow]:
    """Return rows with the highest rating first, ties by ticker.

    Args:
        rows: The rated stocks.
        order: The rating that counts. Stocks without a chance of gain come after those with one,
            sorted by the buy rating "all groups".
    """

    def key(row: ScanRow) -> tuple[bool, float, str]:
        rating = _list_rating(row, order)
        if rating is None:
            return (
                True,
                -round(row.ratings[TimingVariant.ALL_GROUPS].buy, _SORT_DECIMALS),
                row.ticker,
            )
        return False, -rating, row.ticker

    return sorted(rows, key=key)


def _list_rating(row: ScanRow, order: ListOrder | TimingVariant) -> float | None:
    if order == ListOrder.CHANCE:
        return None if row.chance is None else row.chance.value
    return round(row.ratings[order].buy, _SORT_DECIMALS)


def rating_ranks(rows: Iterable[ScanRow], order: ListOrder | TimingVariant) -> dict[str, int]:
    """Return the rank of every stock by a rating, 1 for the highest.

    Equal ratings share the better rank: after two stocks on rank 1 comes rank 3. A stock without
    a chance of gain has no rank by it.
    """
    ranks: dict[str, int] = {}
    rank, previous = 0, None
    for position, row in enumerate(sort_rows(rows, order), start=1):
        rating = _list_rating(row, order)
        if rating is None:
            break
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


def _earlier_day(analysis: PriceAnalysis, sessions: int) -> pd.Timestamp | None:
    dates = analysis.signals.eligible.index
    position = dates.get_loc(pd.Timestamp(analysis.as_of)) - sessions
    return dates[position] if position >= 0 else None


def _ratings_on(
    timing: pd.DataFrame,
    day: pd.Timestamp,
    earlier: pd.Timestamp | None,
    contributions: pd.DataFrame,
    entry_groups: pd.Series | None,
) -> dict[str, StockRating]:
    """Return one variant of the rating, without quality, of every stock that has one on a day.

    `contributions` (tickers x parts) and `entry_groups` (by ticker) are those of the day.
    """
    ratings = {}
    for ticker in timing.columns[timing.loc[day].notna()]:
        today = float(timing.at[day, ticker])
        change = None if earlier is None else plain_value(today - timing.at[earlier, ticker])
        ratings[ticker] = StockRating(
            timing=today,
            buy=today,
            timing_only=True,
            timing_change=change,
            buy_change=change,
            contributions=_plain(contributions.loc[ticker]),
            entry_group=None if entry_groups is None else entry_groups[ticker],
            timing_points=today,
        )
    return ratings


def _buy_ratings(
    rows: Iterable[ScanRow],
    variant: TimingVariant,
    quality: QualityForScan,
    settings: RatingSettings,
) -> dict[str, StockRating]:
    """Return one variant of the rating of every stock, with its quality rating."""
    rated = {row.ticker: row.ratings[variant] for row in rows}
    after = {ticker: quality.current.get(ticker) for ticker in rated}
    today = {ticker: entry and entry.quality.rating for ticker, entry in after.items()}
    before = {ticker: quality.earlier.get(ticker) for ticker in rated}
    changes = {ticker: _difference(today[ticker], before[ticker]) for ticker in rated}
    # The change of a weighted average is the weighted average of the changes.
    buy = buy_rating(
        _two_rows(
            {ticker: rating.timing for ticker, rating in rated.items()},
            {ticker: rating.timing_change for ticker, rating in rated.items()},
        ),
        settings,
        _two_rows(today, changes),
    )

    def value(frame: pd.DataFrame, row: str, ticker: str) -> float | None:
        return plain_value(frame.at[row, ticker])

    return {
        ticker: replace(
            rating,
            buy=value(buy.rating, _TODAY, ticker),
            timing_only=bool(buy.timing_only.at[_TODAY, ticker]),
            # A rating with quality and one without it are not comparable.
            buy_change=value(buy.rating, _CHANGE, ticker)
            if (today[ticker] is None) == (before[ticker] is None)
            else None,
            timing_points=value(buy.timing_points, _TODAY, ticker),
            quality_points=value(buy.quality_points, _TODAY, ticker),
        )
        for ticker, rating in rated.items()
    }


def _difference(after: float | None, before: float | None) -> float | None:
    return None if after is None or before is None else after - before


def _two_rows(
    today: Mapping[str, float | None], change: Mapping[str, float | None]
) -> pd.DataFrame:
    return pd.DataFrame([today, change], index=[_TODAY, _CHANGE], dtype=float)


def _plain(values: pd.Series) -> dict[str, float | bool | None]:
    return {str(name): plain_value(value) for name, value in values.items()}
