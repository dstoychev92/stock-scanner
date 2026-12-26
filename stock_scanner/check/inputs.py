"""Builds the document about one stock that a check is written from. Pure.

It is the document of an explanation with the news of the check, the price reactions and the
dates of the parts that are not as of the check. Neither the time of the check nor the latest
price is in it, so the same data always gives the same fingerprint.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from stock_scanner.backtest.result import BacktestResult
from stock_scanner.check.reaction import Move, Reaction
from stock_scanner.check.sample import CHECK, REACTIONS
from stock_scanner.check.texts import MISSING_TEXTS
from stock_scanner.company.provider import NewsGap, NewsItem
from stock_scanner.config import Settings
from stock_scanner.explain.guidance import NO_GUIDANCE, Guidance
from stock_scanner.explain.inputs import (
    RETURN_DECIMALS,
    StockInput,
    compose_input,
    rounded_number,
    rounded_percent,
    with_ids,
)
from stock_scanner.history.recall import PastEntry
from stock_scanner.scan import ScanResult, ScanRow


@dataclass(frozen=True)
class CheckNews:
    """The news of a check.

    Attributes:
        items: The items that are used, by their ids, the newest first.
        ids: Their ids by news session, the newest session first. Every session with news is
            there.
        counts: The number of all items by session.
    """

    items: dict[str, NewsItem]
    ids: dict[date, list[str]]
    counts: dict[date, int]

    @property
    def left_out(self) -> int:
        """Number of items that are not used."""
        return sum(self.counts.values()) - len(self.items)


@dataclass(frozen=True)
class CheckInput:
    """The document, and the news sessions that an answer may name."""

    stock: StockInput
    sessions: frozenset[date]


def choose_news(sessions: Mapping[date, Sequence[NewsItem]], limit: int) -> CheckNews:
    """Choose the news items of a check so that a busy day does not crowd out the others.

    The newest item of every session is taken first, then the second newest of every session,
    and so on until the limit.

    Args:
        sessions: All items by news session, both the newest first (`by_news_session`).
        limit: The most items to use.
    """
    turns = sorted(
        (
            (turn, place, item)
            for place, items in enumerate(sessions.values())
            for turn, item in enumerate(items)
        ),
        key=lambda entry: entry[:2],
    )
    chosen = {id(item) for _, _, item in turns[:limit]}
    used = {day: [item for item in items if id(item) in chosen] for day, items in sessions.items()}
    numbered = with_ids(item for items in used.values() for item in items)
    ids = iter(numbered)
    return CheckNews(
        items=numbered,
        ids={day: [next(ids) for _ in items] for day, items in used.items()},
        counts={day: len(items) for day, items in sessions.items()},
    )


def build_check_input(
    scan: ScanResult,
    row: ScanRow,
    backtest: BacktestResult,
    news: CheckNews,
    reactions: Iterable[Reaction],
    settings: Settings,
    history: Sequence[PastEntry],
    *,
    market_date: date,
    news_gap: NewsGap | None,
    held_since: date | None = None,
    guidance: Guidance = NO_GUIDANCE,
) -> CheckInput:
    """Build the document of a check.

    Args:
        scan: A scan of this one stock as of the date of the check, with the market conditions
            of the newest stored scan.
        row: The stock in it.
        backtest: The statistics of past cases.
        news: The news of the check.
        reactions: The reactions to it.
        settings: Application settings.
        history: Earlier log entries of the stock, the newest first.
        market_date: The date of the market conditions.
        news_gap: What may be missing in the news; None if nothing is.
        held_since: Since when the user holds the stock; None if the user does not.
        guidance: The approved lessons, and the record of the model that is asked.
    """
    reactions = list(reactions)
    gap = news_gap or NewsGap()
    more = {
        CHECK: {
            "as_of": scan.scan_date.isoformat(),
            "market_conditions_as_of": market_date.isoformat(),
            "company_figures_downloaded_on": None
            if row.quality is None
            else row.quality.fetched_at.date().isoformat(),
            "news_days": settings.check.news_days,
            "news_items_left_out": news.left_out,
            "news_incomplete_days": [day.isoformat() for day in gap.incomplete_days],
            "news_complete_from": None
            if gap.complete_from is None
            else gap.complete_from.isoformat(),
        },
        REACTIONS: {
            "benchmark": settings.universe.benchmark,
            "following_sessions": settings.check.reaction_sessions,
            "volume_sessions": settings.check.volume_sessions,
            "news_sessions": [_reaction(reaction) for reaction in reactions],
        },
    }
    return CheckInput(
        compose_input(
            scan, row, backtest, news.items, settings, history, held_since, guidance, more
        ),
        frozenset(reaction.session for reaction in reactions),
    )


def _reaction(reaction: Reaction) -> dict[str, Any]:
    missing = reaction.volume_missing
    return {
        "session": reaction.session.isoformat(),
        "news_ids": reaction.news_ids,
        "news_items": reaction.news_count,
        "first_day": _move(reaction.first_day),
        "following": _move(reaction.following),
        "volume_ratio": rounded_number(reaction.volume_ratio, RETURN_DECIMALS),
        "volume_missing": None if missing is None else MISSING_TEXTS[missing],
    }


def _move(move: Move) -> dict[str, Any]:
    return {
        "from_close_of": move.start.isoformat(),
        "to_close_of": move.end.isoformat(),
        "stock_percent": rounded_percent(move.stock, RETURN_DECIMALS),
        "benchmark_percent": rounded_percent(move.benchmark, RETURN_DECIMALS),
        "difference_points": rounded_percent(move.difference, RETURN_DECIMALS),
        "missing": None if move.missing is None else MISSING_TEXTS[move.missing],
    }
