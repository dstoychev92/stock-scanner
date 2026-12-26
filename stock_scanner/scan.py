"""The daily scan: rates every stock of an analysed preset on the scan date.

`run_scan` rates the signs of the price analysis for each strategy, `rate_scan` adds company
quality. The second step needs no prices, so it can be repeated when new company
figures arrive. Nothing here downloads or stores anything.

A scan can also have stocks that are rated but not ranked, because the user holds them
(`stock_scanner/unranked.py`). They are kept apart from the others, so that no rank, no count and
no choice of top stocks knows them.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from statistics import fmean

import pandas as pd

from stock_scanner.analysis import PriceAnalysis, UniverseAnalysis
from stock_scanner.chance.score import StockChance
from stock_scanner.config import (
    Settings,
    StrategiesSettings,
    StrategySettings,
    UniverseFilterSettings,
)
from stock_scanner.eligibility import FILTER_TEXTS, failed_filters
from stock_scanner.market_conditions import MarketDay, market_day
from stock_scanner.numeric import plain_value
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.quality import DatedQuality, QualityForScan
from stock_scanner.rating import (
    best_strategy,
    comparable,
    component_scores,
    quality_share,
    strategy_rating,
)
from stock_scanner.signals.engine import DETAIL_COLUMNS
from stock_scanner.strategies import DEFAULT_ORDER, ListOrder, Strategy

NO_DATA = "no_data"
STALE = "stale"
EXCLUSION_TEXTS = {
    NO_DATA: "No price data",
    STALE: "No price on the scan date",
    **FILTER_TEXTS,
}
EXCLUSION_REASONS = list(EXCLUSION_TEXTS)


@dataclass(frozen=True)
class StockRating:
    """The rating of a stock for one strategy on the scan date.

    Attributes:
        rating: 0 to 100: the signs part and company quality, by the weight of the strategy.
        signs: The signs part alone, 0 to 100.
        signs_only: Whether company quality should be part of `rating`, but is missing.
        scores: The score of each component, 0 to 100, by its id.
        contributions: The points that each component adds to `rating`, by its id.
        quality_points: The points that company quality adds. They and the contributions add up to
            `rating`.
        signs_change: The change of `signs` against `ScanResult.change_sessions` sessions earlier;
            None if the stock had no rating then.
        rating_change: The same for `rating`; None also if company quality is part of it on only
            one of the two days.
    """

    rating: float
    signs: float
    signs_only: bool
    scores: dict[str, float]
    contributions: dict[str, float]
    quality_points: float
    signs_change: float | None
    rating_change: float | None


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
class Unranked:
    """Why a rated stock has no rank: it is rated only because the user holds it.

    Attributes:
        outside_list: Whether it is not in the scanned list.
        failed_filters: The universe filters that it fails, names from `FILTER_NAMES`; can be
            empty only for a stock outside the list.
    """

    outside_list: bool
    failed_filters: list[str]


@dataclass(frozen=True)
class ScanRow:
    """One rated stock.

    Attributes:
        ticker: Canonical ticker.
        name: Company name.
        sector: Sector in the member list.
        close: The price at which it traded at the close, without any adjustment.
        ratings: The ratings by strategy.
        best_strategy: The strategy that fits it best (`best_strategy`); None if none does.
        group_scores: Score per signal group.
        signals: Ids of the active signals.
        details: The values behind the signals (`DETAIL_COLUMNS`); None where unknown.
        quality: The company quality; None without figures recent enough to be used.
        earnings: The next earnings report; None before `with_earnings`.
        no_quality_reason: Why there is no quality rating, as a sentence; None if there is one,
            and before `rate_scan`.
        chance: The chance of gain, which is evidence and no rating; None if there was no model.
        warnings: Ids of the active warning signs, which change no rating; None in scans stored
            before there were any.
        unranked: Why it has no rank; None for a ranked stock.
    """

    ticker: str
    name: str
    sector: str
    close: float
    ratings: dict[str, StockRating]
    best_strategy: str | None
    group_scores: dict[str, float]
    signals: list[str]
    details: dict[str, float | bool | None]
    quality: DatedQuality | None = None
    earnings: NextEarnings | None = None
    no_quality_reason: str | None = None
    chance: StockChance | None = None
    warnings: list[str] | None = None
    unranked: Unranked | None = None

    @property
    def signs_only(self) -> bool:
        """Whether a rating of it lacks the quality rating that should be part of it."""
        return any(rating.signs_only for rating in self.ratings.values())

    @property
    def highest_rating(self) -> float:
        """The highest of its ratings: that of the best strategy, if there is one."""
        return max(rating.rating for rating in self.ratings.values())

    @property
    def mean_rating(self) -> float:
        """The mean of its ratings: how well it fits all strategies together."""
        return fmean(rating.rating for rating in self.ratings.values())

    def rating_by(self, order: ListOrder) -> float:
        """Return the rating that an order of the list compares."""
        if order.strategy is None:
            return self.highest_rating
        return self.ratings[order.strategy].rating


@dataclass(frozen=True)
class ExcludedStock:
    """A member, or a held stock outside the list, without a rating, and why.

    `reasons` are names from `EXCLUSION_REASONS`: `no_data` without any bar, `stale` with
    bars but none on the scan date, else the universe filters it fails. `close` is None
    without a bar on the scan date.
    """

    ticker: str
    name: str
    sector: str
    close: float | None
    reasons: list[str]
    outside_list: bool = False


@dataclass(frozen=True)
class ScanCounts:
    """Totals of the scanned list. A stock that fails two filters counts under both reasons.

    A member that is rated all the same because the user holds it counts as excluded, and a held
    stock outside the list does not count: the totals are the same whatever the user holds.
    """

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

    `rows` are in the default order (`DEFAULT_ORDER`), `excluded` by ticker. The rating changes in
    `rows` are against `change_sessions` sessions earlier. `min_rating` is the rating from which
    on a strategy fitted a stock. `unranked` are rated stocks without a rank, in the default order.
    `weights_version` is the version of the weights in the ratings, 0 for those of the settings
    files.
    """

    scan_date: date
    created_at: datetime
    preset: str
    counts: ScanCounts
    market: MarketDay
    change_sessions: int
    min_rating: float
    rows: list[ScanRow]
    excluded: list[ExcludedStock]
    unranked: list[ScanRow] = field(default_factory=list)
    weights_version: int = 0

    @property
    def rated(self) -> list[ScanRow]:
        """All rated stocks: the ranked ones, then those without a rank."""
        return [*self.rows, *self.unranked]

    @property
    def signs_only_count(self) -> int:
        """Number of ranked stocks with a rating that lacks company quality."""
        return sum(row.signs_only for row in self.rows)

    @property
    def signs_only(self) -> bool:
        """Whether that is so for all of them."""
        return self.signs_only_count == len(self.rows)


def run_scan(analysis: UniverseAnalysis, settings: Settings) -> ScanResult:
    """Rate the signs of every stock of an analysed preset on the scan date.

    Company quality is missing in the ratings; `rate_scan` adds it.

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
        min_rating=settings.strategies.min_rating,
        rows=sort_rows(rows, DEFAULT_ORDER),
        excluded=sorted(excluded, key=lambda stock: stock.ticker),
        weights_version=settings.strategies.weights_version,
    )


def rate_stocks(
    analysis: PriceAnalysis, settings: Settings
) -> tuple[list[ScanRow], list[ExcludedStock]]:
    """Rate the signs of the analysed stocks on the scan date, in the order of the members.

    Returns:
        The rated stocks, without company quality in their ratings, and those without a rating.
    """
    members, bars, scan_date = analysis.members, analysis.bars, analysis.as_of
    signals, groups = analysis.signals, analysis.groups

    day = pd.Timestamp(scan_date)
    earlier = _earlier_day(analysis, settings.scan.change_sessions)
    today = {signal: frame.loc[[day]] for signal, frame in signals.active.items()}
    ratings = {
        strategy: _signs_on(
            frame,
            day,
            earlier,
            component_scores(today, settings.strategies.of(strategy)),
            settings.strategies.of(strategy),
        )
        for strategy, frame in analysis.signs.items()
    }
    scores = pd.DataFrame({str(group): frame.loc[day] for group, frame in groups.items()})
    active = pd.DataFrame({signal: frame.loc[day] for signal, frame in signals.active.items()})
    warnings = pd.DataFrame({sign: frame.loc[day] for sign, frame in signals.warnings.items()})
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
            own = {str(strategy): ratings[strategy][ticker] for strategy in ratings}
            rows.append(
                ScanRow(
                    ticker=ticker,
                    name=member["name"],
                    sector=member["sector"],
                    close=close,
                    ratings=own,
                    best_strategy=_best(own, settings.strategies),
                    group_scores=_plain(scores.loc[ticker]),
                    signals=[signal for signal, on in active.loc[ticker].items() if on],
                    details=_plain(details),
                    warnings=[sign for sign, on in warnings.loc[ticker].items() if on],
                )
            )
            continue
        reasons = exclusion_reasons(adjusted, scan_date, settings.universe.filters)
        excluded.append(ExcludedStock(ticker, member["name"], member["sector"], close, reasons))
    return rows, excluded


def rate_scan(
    scan: ScanResult, quality: QualityForScan, settings: StrategiesSettings, moment: datetime
) -> ScanResult:
    """Return a scan with ratings made of its signs and of company quality.

    Only what comes from the signs is used of the ratings in it, so it may have been rated before.

    Args:
        scan: The result of `run_scan`, or of an earlier call.
        quality: The quality ratings as of `moment`.
        settings: The weights of the strategies.
        moment: The time of this rating.
    """

    def rated(row: ScanRow) -> ScanRow:
        current = quality.current.get(row.ticker)
        today = None if current is None else current.quality.rating
        before = quality.earlier.get(row.ticker)
        ratings = {
            name: _with_quality(rating, settings.of(Strategy(name)), today, before)
            for name, rating in row.ratings.items()
        }
        return replace(
            row,
            ratings=ratings,
            best_strategy=_best(ratings, settings),
            quality=current,
            no_quality_reason=quality.reasons.get(row.ticker),
        )

    scan = _with_rows(scan, rated)
    return replace(
        scan,
        created_at=moment,
        min_rating=settings.min_rating,
        rows=sort_rows(scan.rows, DEFAULT_ORDER),
        unranked=sort_rows(scan.unranked, DEFAULT_ORDER),
    )


def with_chances(scan: ScanResult, chances: Mapping[str, StockChance]) -> ScanResult:
    """Return a scan with the chance of gain of its stocks.

    Args:
        scan: The scan. A chance that it has already is replaced.
        chances: By ticker. A stock that is not in it has none.
    """
    return _with_rows(scan, lambda row: replace(row, chance=chances.get(row.ticker)))


def with_earnings(scan: ScanResult, earnings: Mapping[str, NextEarnings]) -> ScanResult:
    """Return a scan with the next earnings report of every stock. No rating changes."""
    return _with_rows(scan, lambda row: replace(row, earnings=earnings[row.ticker]))


def change_date(analysis: PriceAnalysis, settings: Settings) -> date | None:
    """Return the date that the changes of a scan are measured from; None if it is too early."""
    earlier = _earlier_day(analysis, settings.scan.change_sessions)
    return None if earlier is None else earlier.date()


def sort_rows(rows: Iterable[ScanRow], order: ListOrder) -> list[ScanRow]:
    """Return rows with the highest rating first. Every list and every choice of stocks uses it.

    Of stocks with equal ratings the one with the higher mean of its ratings comes first: it fits
    several strategies and not only one. Only then the ticker decides.

    In the order by the best strategy, stocks that no strategy fits come last by themselves:
    their highest rating is below the lowest one that fits.
    """
    return sorted(
        rows,
        key=lambda row: (
            -comparable(row.rating_by(order)),
            -comparable(row.mean_rating),
            row.ticker,
        ),
    )


def rating_ranks(rows: Iterable[ScanRow], order: ListOrder) -> dict[str, int]:
    """Return the rank of every stock in one order of the list, 1 for the highest rating.

    Equal ratings share the better rank: after two stocks on rank 1 comes rank 3. What puts them
    in order (`sort_rows`) does not change the rank. The stocks are returned in that order.
    """
    ranks: dict[str, int] = {}
    rank, previous = 0, None
    for position, row in enumerate(sort_rows(rows, order), start=1):
        rating = comparable(row.rating_by(order))
        if rating != previous:
            rank, previous = position, rating
        ranks[row.ticker] = rank
    return ranks


def exclusion_reasons(
    adjusted: pd.DataFrame | None, day: date, filters: UniverseFilterSettings
) -> list[str]:
    """Return why a stock has no rating on a day; empty if it is eligible.

    Args:
        adjusted: Its adjusted bars; None without any.
        day: The scan date.
        filters: The universe filters.
    """
    if adjusted is None:
        return [NO_DATA]
    if pd.Timestamp(day) not in adjusted.index:
        return [STALE]
    return failed_filters(adjusted, filters, day)


def _with_rows(scan: ScanResult, change: Callable[[ScanRow], ScanRow]) -> ScanResult:
    """Return a scan with every rated stock changed, ranked or not."""
    return replace(
        scan,
        rows=[change(row) for row in scan.rows],
        unranked=[change(row) for row in scan.unranked],
    )


def _earlier_day(analysis: PriceAnalysis, sessions: int) -> pd.Timestamp | None:
    dates = analysis.signals.eligible.index
    position = dates.get_loc(pd.Timestamp(analysis.as_of)) - sessions
    return dates[position] if position >= 0 else None


def _best(ratings: Mapping[str, StockRating], settings: StrategiesSettings) -> str | None:
    values = {strategy: rating.rating for strategy, rating in ratings.items()}
    best = best_strategy(values, settings.min_rating)
    return None if best is None else str(best)


def _signs_on(
    signs: pd.DataFrame,
    day: pd.Timestamp,
    earlier: pd.Timestamp | None,
    scores: Mapping[str, pd.DataFrame],
    settings: StrategySettings,
) -> dict[str, StockRating]:
    """Return the rating of one strategy, without quality, of every stock that has one on a day.

    `scores` are those of the components on the day.
    """
    by_ticker = pd.DataFrame({name: frame.loc[day] for name, frame in scores.items()})
    ratings = {}
    for ticker in signs.columns[signs.loc[day].notna()]:
        today = float(signs.at[day, ticker])
        change = None if earlier is None else plain_value(today - signs.at[earlier, ticker])
        ratings[ticker] = _rating_of(_plain(by_ticker.loc[ticker]), change, settings, None, change)
    return ratings


def _with_quality(
    rating: StockRating, settings: StrategySettings, today: float | None, before: float | None
) -> StockRating:
    """Return a rating with company quality.

    Args:
        rating: The rating; what is in it of an earlier quality rating does not matter.
        settings: The weights of the strategy.
        today: The quality rating now; None without one.
        before: That of the day that changes are measured from.
    """
    signs_change = rating.signs_change
    share = quality_share(settings, today)
    if share != quality_share(settings, before) or signs_change is None:
        # A rating with quality and one without it are not comparable.
        change = None
    elif share == 0:
        change = signs_change
    else:
        # The change of a weighted average is the weighted average of the changes.
        change = (1 - share) * signs_change + share * (today - before)
    return _rating_of(rating.scores, signs_change, settings, today, change)


def _rating_of(
    scores: dict[str, float],
    signs_change: float | None,
    settings: StrategySettings,
    quality: float | None,
    change: float | None,
) -> StockRating:
    made = strategy_rating(scores, settings, quality)
    return StockRating(
        rating=made.rating,
        signs=made.signs,
        signs_only=made.signs_only,
        scores=scores,
        contributions=made.contributions,
        quality_points=made.quality_points,
        signs_change=signs_change,
        rating_change=change,
    )


def _plain(values: pd.Series) -> dict[str, float | bool | None]:
    return {str(name): plain_value(value) for name, value in values.items()}
