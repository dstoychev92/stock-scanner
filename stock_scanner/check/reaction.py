"""How the price of a stock reacted to its news. Pure functions on bars and news items.

The news session of an item is the first session that closes after the item was published. The
first reaction is the move from the close before that session to its close, the following one the
move over the sessions after it. Both are on prices adjusted for splits and dividends, like the
returns of the backtest and the history log. A figure exists only when all its sessions are
finished and have a price; nothing is ever computed from part of a session.
"""

from collections.abc import Iterable, Sequence
from datetime import date
from enum import StrEnum

import pandas as pd

from stock_scanner.company.provider import NewsItem
from stock_scanner.config import CheckSettings
from stock_scanner.explain.explanation import Record
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.numeric import relative_change


class MissingFigure(StrEnum):
    """Why a figure, or a part of it, does not exist."""

    NOT_FINISHED = "not_finished"
    NO_PRICE = "no_price"
    NO_BENCHMARK_PRICE = "no_benchmark_price"
    NO_VOLUME = "no_volume"


class Move(Record):
    """The move of a stock and of the benchmark between the closes of two sessions.

    Attributes:
        start: The session at whose close the move starts.
        end: The session at whose close it ends.
        stock: The return of the stock as a fraction; None if it is unknown.
        benchmark: That of the benchmark.
        difference: The first minus the second.
        missing: Why one of them is None; None if all are known.
    """

    start: date
    end: date
    stock: float | None = None
    benchmark: float | None = None
    difference: float | None = None
    missing: MissingFigure | None = None


class Reaction(Record):
    """The reaction to the news of one session.

    Attributes:
        session: The news session.
        news_ids: The items of the session that the check uses, by their ids there.
        news_count: How many items the session had in all.
        first_day: From the close before the session to its close.
        following: From its close over the sessions after it.
        volume_ratio: The volume of the session divided by the mean of the sessions before it;
            None if it is unknown.
        volume_missing: Why it is None.
    """

    session: date
    news_ids: list[str]
    news_count: int
    first_day: Move
    following: Move
    volume_ratio: float | None = None
    volume_missing: MissingFigure | None = None


def by_news_session(
    items: Iterable[NewsItem], calendar: MarketCalendar
) -> dict[date, list[NewsItem]]:
    """Return news items by their news session, the newest session and the newest item first."""
    newest_first = sorted(
        items, key=lambda item: (item.published_at, item.provider_id), reverse=True
    )
    sessions: dict[date, list[NewsItem]] = {}
    for item in newest_first:
        sessions.setdefault(calendar.session_closing_after(item.published_at), []).append(item)
    return sessions


def measure_reaction(
    session: date,
    news_ids: Sequence[str],
    news_count: int,
    stock: pd.DataFrame,
    benchmark: pd.DataFrame,
    calendar: MarketCalendar,
    settings: CheckSettings,
) -> Reaction:
    """Measure the reaction to the news of one session.

    Args:
        session: The news session.
        news_ids: Ids of its items.
        news_count: Number of all its items.
        stock: Adjusted bars of the stock (`adjusted_bars`), of finished sessions only; not empty.
        benchmark: Adjusted bars of the benchmark.
        calendar: The sessions of the exchange.
        settings: How many sessions the following move and the mean volume cover.
    """
    ratio, volume_missing = _volume_ratio(session, stock["volume"], calendar, settings)
    before = calendar.session_before(session, 1)
    after = calendar.session_after(session, settings.reaction_sessions)
    first_day = _move(before, session, stock["close"], benchmark["close"])
    following = _move(session, after, stock["close"], benchmark["close"])
    return Reaction(
        session=session,
        news_ids=list(news_ids),
        news_count=news_count,
        first_day=first_day,
        following=following,
        volume_ratio=ratio,
        volume_missing=volume_missing,
    )


def _move(start: date, end: date, stock: pd.Series, benchmark: pd.Series) -> Move:
    missing = _missing_price([start, end], stock)
    if missing is not None:
        return Move(start=start, end=end, missing=missing)
    change = _change(start, end, stock)
    if _missing_price([start, end], benchmark) is not None:
        return Move(start=start, end=end, stock=change, missing=MissingFigure.NO_BENCHMARK_PRICE)
    market = _change(start, end, benchmark)
    return Move(start=start, end=end, stock=change, benchmark=market, difference=change - market)


def _missing_price(sessions: Iterable[date], values: pd.Series) -> MissingFigure | None:
    """Return why a series lacks one of some sessions; None if it has them all."""
    absent = [day for day in map(pd.Timestamp, sessions) if day not in values.index]
    if not absent:
        return None
    # A session in the middle of the history stays without a price, a later one may get it.
    is_gap = min(absent) <= values.index[-1]
    return MissingFigure.NO_PRICE if is_gap else MissingFigure.NOT_FINISHED


def _change(start: date, end: date, closes: pd.Series) -> float:
    return relative_change(float(closes[pd.Timestamp(start)]), float(closes[pd.Timestamp(end)]))


def _volume_ratio(
    session: date, volumes: pd.Series, calendar: MarketCalendar, settings: CheckSettings
) -> tuple[float | None, MissingFigure | None]:
    """Return the volume of a session against the mean of those before it, or why there is none.

    The volumes in the cache are adjusted for splits, so they can be compared across one.
    """
    missing = _missing_price([session], volumes)
    if missing is not None:
        return None, missing
    first = calendar.session_before(session, settings.volume_sessions)
    last = calendar.session_before(session, 1)
    before = volumes.reindex(pd.DatetimeIndex(calendar.sessions_between(first, last)))
    today, mean = float(volumes[pd.Timestamp(session)]), float(before.mean(skipna=False))
    if pd.isna(today) or pd.isna(mean) or mean == 0:
        return None, MissingFigure.NO_VOLUME
    return today / mean, None
