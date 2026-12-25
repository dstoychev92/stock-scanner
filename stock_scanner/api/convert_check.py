"""Turns a check on demand into its JSON shape."""

from stock_scanner.api.convert import level_response, source_response, written_explanation
from stock_scanner.api.convert_chance import chance_out
from stock_scanner.api.schemas import (
    CheckedStockOut,
    CheckNewsOut,
    CheckQualityOut,
    CheckRatingOut,
    CheckResponse,
    CheckTopicOut,
    EarningsOut,
    LatestPriceOut,
    ReactionMoveOut,
    ReactionOut,
    ReactionStatementOut,
    StoredCheckResponse,
    WrittenCheckOut,
)
from stock_scanner.check.reaction import MissingFigure, Move, Reaction
from stock_scanner.check.result import CheckedStock, CheckResult, CheckState
from stock_scanner.check.texts import (
    MISSING_TEXTS,
    ORIGIN_NOTES,
    UNRATED_TEXT,
    following_name,
    left_out_text,
    news_origin_text,
    not_stored_text,
    volume_name,
)
from stock_scanner.config import Settings
from stock_scanner.explain.sample import without_markers
from stock_scanner.explain.selection import SAMPLE_PROVIDER
from stock_scanner.rating import rating_color
from stock_scanner.strategies import rating_name


def stored_check_response(
    ticker: str, result: CheckResult | None, settings: Settings
) -> StoredCheckResponse:
    """Return the stored check of a stock, or that there is none."""
    return StoredCheckResponse(
        ticker=ticker,
        check=None if result is None else check_response(result, settings),
        empty=not_stored_text(ticker) if result is None else None,
    )


def check_response(result: CheckResult, settings: Settings) -> CheckResponse:
    """Return a check with the names, colours and sentences that belong to it."""
    check = result.check
    return CheckResponse(
        ticker=check.ticker,
        name=check.name,
        sector=check.sector,
        state=result.state,
        message=UNRATED_TEXT if result.state == CheckState.UNRATED else result.problem,
        origin=result.origin,
        origin_text=ORIGIN_NOTES[result.origin],
        checked_at=check.checked_at,
        as_of=check.as_of,
        close=check.close,
        market_date=check.scan_date,
        backtest_date=check.backtest_as_of,
        news_text=news_origin_text(check),
        latest_price=None if check.quote is None else LatestPriceOut(**check.quote.model_dump()),
        notices=check.notices,
        news=[CheckNewsOut(**item.model_dump()) for item in check.news],
        news_left_out=left_out_text(check.news_left_out),
        benchmark=check.benchmark,
        following_name=following_name(check.reaction_sessions),
        volume_name=volume_name(check.volume_sessions),
        reactions=[_reaction(reaction) for reaction in check.reactions],
        rated=None if check.rated is None else _rated(check.rated, settings),
        not_rated=check.not_rated_because,
        written=_written(result, settings),
    )


def _rated(stock: CheckedStock, settings: Settings) -> CheckedStockOut:
    colors = settings.rating.color
    ratings = [
        CheckRatingOut(
            id=name,
            name=rating_name(name),
            **rating.model_dump(),
            color=rating_color(rating.rating, colors),
        )
        for name, rating in stock.ratings.items()
    ]
    level = stock.invalidation
    return CheckedStockOut(
        ratings=ratings,
        best_strategy=stock.best_strategy,
        chance=chance_out(stock.chance),
        signals=stock.signals,
        warnings=stock.warnings,
        invalidation=None if level is None else level_response(level.price, level.name),
        quality=None
        if stock.quality_from is None
        else CheckQualityOut(
            rating=stock.quality,
            color=rating_color(stock.quality, colors),
            fetched_at=stock.quality_from,
        ),
        no_quality_reason=stock.no_quality_reason,
        earnings=EarningsOut(
            date=stock.earnings, sessions=stock.earnings_sessions, soon=stock.earnings_soon
        ),
    )


def _reaction(reaction: Reaction) -> ReactionOut:
    return ReactionOut(
        session=reaction.session,
        news_count=reaction.news_count,
        first_day=_move(reaction.first_day),
        following=_move(reaction.following),
        volume_ratio=reaction.volume_ratio,
        volume_missing=_missing(reaction.volume_missing),
    )


def _move(move: Move) -> ReactionMoveOut:
    return ReactionMoveOut(
        start=move.start,
        end=move.end,
        stock=move.stock,
        benchmark=move.benchmark,
        difference=move.difference,
        missing=_missing(move.missing),
    )


def _missing(reason: MissingFigure | None) -> str | None:
    return None if reason is None else MISSING_TEXTS[reason]


def _written(result: CheckResult, settings: Settings) -> WrittenCheckOut | None:
    answer, author = result.answer, result.author
    if answer is None or author is None or result.written_at is None:
        return None
    # The explanation loses its markers where all explanations do.
    parts = answer.parts
    if author.provider == SAMPLE_PROVIDER:
        parts = without_markers(parts)
    return WrittenCheckOut(
        created_at=result.written_at,
        explanation=written_explanation(
            answer.explanation, author.provider, author.model, author.answered_by, settings
        ),
        what_happened=[
            CheckTopicOut(
                title=topic.title,
                text=topic.text,
                sources=[source_response(item) for item in topic.sources],
            )
            for topic in parts.what_happened
        ],
        price_reaction=[
            ReactionStatementOut(text=statement.text, sessions=statement.sessions)
            for statement in parts.price_reaction
        ],
        what_to_watch=parts.what_to_watch,
    )
