"""Turns the portfolio into JSON shapes, and a filled-in form into what is recorded.

Here the exact numbers become those of JSON. A 64-bit number holds about 15 digits, far more than
a cent of any amount that can be typed in needs, and none of them is computed with again.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal

from stock_scanner.alerts.alert import LoggedAlert
from stock_scanner.api.convert import level_response, log_source_response
from stock_scanner.api.convert_alerts import short_alert
from stock_scanner.api.schemas import (
    BrokenHistoryOut,
    IndexComparisonOut,
    IndexFiguresOut,
    LevelStatusOut,
    MovementOut,
    PlanLevelOut,
    PlanStatusOut,
    PortfolioPrefillResponse,
    PortfolioResponse,
    PortfolioTotalsOut,
    PositionOut,
    PositionResponse,
    PurchaseOut,
    PurchaseSnapshotOut,
    RatingsNowOut,
    RecordedTransactionResponse,
    ShownOutlookOut,
    ShownPlanOut,
    ShownRatingOut,
    SplitOut,
    TransactionOut,
    TransactionValues,
    ValuationOut,
)
from stock_scanner.config import Settings
from stock_scanner.explain.texts import base_rate_text, outlook_text
from stock_scanner.plans.texts import LEVEL_NAMES, PLAN_NAMES
from stock_scanner.portfolio import texts
from stock_scanner.portfolio.benchmark import IndexFigures
from stock_scanner.portfolio.plan_status import (
    LevelStatus,
    PlanStatus,
    level_sentence,
    plan_sentences,
)
from stock_scanner.portfolio.positions import Movement, Valuation
from stock_scanner.portfolio.snapshot import (
    PurchaseSnapshot,
    ShownOutlook,
    ShownPlan,
    ShownRating,
    SnapshotState,
)
from stock_scanner.portfolio.splits import AdjustedTransaction, Split
from stock_scanner.portfolio.summary import Totals
from stock_scanner.portfolio.transactions import TransactionForm
from stock_scanner.portfolio.view import (
    PortfolioView,
    PositionView,
    Prefill,
    PurchaseView,
    RatingsNow,
)
from stock_scanner.rating import rating_color
from stock_scanner.strategies import Strategy

# The current alerts of the positions, by stock and opening day.
PositionAlerts = Mapping[tuple[str, date], Sequence[LoggedAlert]]

_NOT_RATED_THEN = {
    SnapshotState.EXCLUDED: texts.EXCLUDED_THEN_TEXT,
    SnapshotState.NOT_IN_SCAN: texts.NOT_IN_SCAN_THEN_TEXT,
    SnapshotState.NO_SCAN: texts.NO_SCAN_THEN_TEXT,
}


def transaction_form(values: TransactionValues) -> TransactionForm:
    """Return what the user typed as the portfolio takes it."""
    return TransactionForm(
        day=values.date,
        price=values.price,
        shares=values.shares,
        amount=values.amount,
        fees=values.fees,
        note=values.note,
    )


def portfolio_response(
    view: PortfolioView, alerts: PositionAlerts, settings: Settings
) -> PortfolioResponse:
    """Return the whole portfolio."""
    return PortfolioResponse(
        today=view.today,
        currency=settings.market.currency,
        benchmark=settings.universe.benchmark,
        open_positions=[_position(entry, alerts, settings) for entry in view.open_positions],
        closed_positions=[_position(entry, alerts, settings) for entry in view.closed_positions],
        broken=[
            BrokenHistoryOut(
                ticker=entry.ticker,
                problem=entry.problem,
                transactions=[transaction_response(own) for own in entry.transactions],
                splits=[split_response(split) for split in entry.splits],
            )
            for entry in view.broken
        ],
        totals=_totals(view.totals),
        notes=texts.portfolio_notes(settings),
    )


def position_response(
    entry: PositionView, alerts: PositionAlerts, today: date, settings: Settings
) -> PositionResponse:
    """Return one position with its transactions."""
    return PositionResponse(
        today=today,
        currency=settings.market.currency,
        benchmark=settings.universe.benchmark,
        position=_position(entry, alerts, settings),
        movements=[_movement(own) for own in entry.position.movements],
        notes=texts.portfolio_notes(settings),
    )


def recorded_response(
    entry: AdjustedTransaction, snapshot: PurchaseSnapshot | None, settings: Settings
) -> RecordedTransactionResponse:
    """Return a transaction that was just stored or changed."""
    return RecordedTransactionResponse(
        transaction=transaction_response(entry),
        snapshot=None if snapshot is None else _snapshot(snapshot, entry.transaction.day, settings),
    )


def prefill_response(prefill: Prefill) -> PortfolioPrefillResponse:
    """Return what the forms for a stock start with."""
    price = prefill.price
    return PortfolioPrefillResponse(
        ticker=prefill.ticker,
        name=prefill.name,
        today=prefill.today,
        price=None if price is None else float(price.price),
        price_date=None if price is None else price.day,
        best_strategy=prefill.best_strategy,
        shares_held=_number(prefill.shares_held),
    )


def transaction_response(entry: AdjustedTransaction) -> TransactionOut:
    """Return a transaction as typed and in today's shares."""
    own = entry.transaction
    return TransactionOut(
        id=own.id,
        ticker=own.ticker,
        kind=own.kind,
        date=own.day,
        price=float(own.price),
        shares=float(own.shares),
        fees=float(own.fees),
        note=own.note,
        created_at=own.created_at,
        changed_at=own.changed_at,
        money=float(own.money),
        split_adjusted_shares=float(entry.shares),
        split_adjusted_price=float(entry.price),
    )


def split_response(split: Split) -> SplitOut:
    """Return a split and whether it is applied."""
    return SplitOut(
        date=split.day,
        new_shares=split.ratio.numerator,
        old_shares=split.ratio.denominator,
        ratio_text=texts.split_ratio_text(split.ratio),
        is_doubtful=not split.is_plain,
        applied=split.is_applied,
        decided_by_user=split.decision is not None,
        is_waiting=split.is_waiting,
        sentence=texts.split_text(split),
    )


def _position(entry: PositionView, alerts: PositionAlerts, settings: Settings) -> PositionOut:
    position, index = entry.position, entry.figures.index
    return PositionOut(
        id=position.id,
        ticker=position.ticker,
        name=entry.name,
        is_open=position.is_open,
        opened_on=position.opened_on,
        changed_on=position.changed_on,
        closed_on=position.closed_on,
        days_held=entry.days_held,
        shares=float(position.shares),
        average_cost=_number(position.average_cost),
        cost_basis=float(position.cost_basis),
        valuation=_valuation(entry.figures.valuation),
        total_cost=float(position.total_cost),
        total_proceeds=float(position.total_proceeds),
        realised=float(position.realised),
        realised_return=_number(position.realised_return),
        index=IndexComparisonOut(
            figures=_index_figures(index.figures),
            plain_return=_number(index.plain_return),
            until=index.until,
            difference=_number(index.difference),
            problem=index.problem,
        ),
        purchases=[_purchase(own, settings) for own in entry.purchases],
        ratings_now=_ratings_now(entry.ratings_now, settings),
        splits=[split_response(split) for split in position.splits],
        alerts=[
            short_alert(alert, settings)
            for alert in alerts.get((position.ticker, position.opened_on), ())
        ],
        notices=list(entry.notices),
    )


def _movement(movement: Movement) -> MovementOut:
    return MovementOut(
        transaction=transaction_response(movement.entry),
        shares_after=float(movement.shares),
        cost_after=float(movement.cost),
        average_cost=_number(movement.average_cost),
        sold_cost=_number(movement.sold_cost),
        realised=_number(movement.realised),
    )


def _purchase(entry: PurchaseView, settings: Settings) -> PurchaseOut:
    own = entry.movement.transaction
    return PurchaseOut(
        transaction_id=own.id,
        date=own.day,
        snapshot=_snapshot(entry.snapshot, own.day, settings),
        plan=None if entry.plan is None else _plan_status(entry.plan, own.day),
        invalidation=None if entry.level is None else _level_status(entry.level),
    )


def _snapshot(snapshot: PurchaseSnapshot, bought: date, settings: Settings) -> PurchaseSnapshotOut:
    level, market = snapshot.invalidation, snapshot.market
    late = snapshot.scan_date and texts.snapshot_date_text(snapshot.scan_date, bought)
    return PurchaseSnapshotOut(
        taken_at=snapshot.taken_at,
        state=snapshot.state,
        message=_NOT_RATED_THEN.get(snapshot.state),
        scan_date=snapshot.scan_date,
        date_note=late,
        close=snapshot.close,
        ratings=_ratings(snapshot.ratings, settings),
        best_strategy=snapshot.best_strategy,
        signals=list(snapshot.signals),
        warnings=None if snapshot.warnings is None else list(snapshot.warnings),
        quality=snapshot.quality,
        invalidation=None if level is None else level_response(level.price, level.name),
        market_score=None if market is None else market.score,
        market_text=None if market is None else market.text,
        outlook=None if snapshot.outlook is None else _outlook(snapshot.outlook),
        strategy=snapshot.strategy,
        plan=None if snapshot.plan is None else _shown_plan(snapshot.plan),
    )


def _ratings(ratings: Mapping[Strategy, ShownRating], settings: Settings) -> list[ShownRatingOut]:
    return [
        ShownRatingOut(
            strategy=strategy,
            base=rating.base,
            adjustment=rating.adjustment,
            final=rating.final,
            color=rating_color(rating.final, settings.rating.color),
        )
        for strategy, rating in ratings.items()
    ]


def _outlook(shown: ShownOutlook) -> ShownOutlookOut:
    outlook = shown.outlook
    return ShownOutlookOut(
        direction=outlook.direction,
        probability_percent=outlook.probability_percent,
        horizon_sessions=outlook.horizon_sessions,
        text=outlook_text(outlook),
        base_rate=None if outlook.base_rate is None else base_rate_text(outlook),
        is_sample=shown.is_sample,
        source=log_source_response(shown.source),
        as_of=shown.as_of,
        written_at=shown.written_at,
    )


def _shown_plan(plan: ShownPlan) -> ShownPlanOut:
    return ShownPlanOut(
        day=plan.day,
        reference_price=plan.reference_price,
        levels=[
            PlanLevelOut(name=LEVEL_NAMES[level.id], **level.model_dump()) for level in plan.levels
        ],
        max_sessions=plan.max_sessions,
        time_limit_rule=plan.time_limit_rule,
        problem=plan.problem,
    )


def _plan_status(status: PlanStatus, bought: date) -> PlanStatusOut:
    return PlanStatusOut(
        strategy=status.strategy,
        name=PLAN_NAMES[status.strategy],
        day=status.day,
        problem=status.problem,
        session=status.session,
        until=status.until,
        stop=status.stop,
        stop_reached_on=status.stop_reached_on,
        target=status.target,
        target_reached_on=status.target_reached_on,
        max_sessions=status.max_sessions,
        time_limit_on=status.time_limit_on,
        exit_level=status.exit_level,
        closed_below_on=status.closed_below_on,
        ended_by=status.ended_by,
        ended_on=status.ended_on,
        sentences=plan_sentences(status, bought),
    )


def _level_status(status: LevelStatus) -> LevelStatusOut:
    return LevelStatusOut(
        price=status.price,
        name=status.name,
        since=status.since,
        closes=status.closes,
        closed_below_on=status.closed_below_on,
        sentence=level_sentence(status),
    )


def _ratings_now(now: RatingsNow | None, settings: Settings) -> RatingsNowOut | None:
    if now is None:
        return None
    return RatingsNowOut(
        scan_date=now.scan_date,
        ratings=_ratings(now.ratings, settings),
        best_strategy=now.best_strategy,
        message=None if now.ratings else texts.NOT_RATED_NOW_TEXT,
    )


def _valuation(valuation: Valuation | None) -> ValuationOut | None:
    if valuation is None:
        return None
    return ValuationOut(
        price=float(valuation.price),
        price_date=valuation.day,
        value=float(valuation.value),
        unrealised=float(valuation.unrealised),
        unrealised_return=float(valuation.unrealised_return),
    )


def _index_figures(figures: IndexFigures | None) -> IndexFiguresOut | None:
    if figures is None:
        return None
    return IndexFiguresOut(
        paid_in=float(figures.paid_in),
        paid_out=float(figures.paid_out),
        value=float(figures.value),
        result=float(figures.result),
        result_return=float(figures.result_return),
    )


def _totals(totals: Totals) -> PortfolioTotalsOut:
    return PortfolioTotalsOut(
        invested=float(totals.invested),
        value=float(totals.value),
        unrealised=float(totals.unrealised),
        unrealised_return=_number(totals.unrealised_return),
        realised=float(totals.realised),
        index=_index_figures(totals.index.figures),
        index_difference=_number(totals.index.difference),
        without_price=list(totals.without_price),
        left_out=list(totals.left_out),
        waiting_splits=list(totals.waiting_splits),
    )


def _number(value: Decimal | None) -> float | None:
    return None if value is None else float(value)
