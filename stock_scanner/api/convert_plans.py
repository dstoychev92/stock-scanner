"""Turns the plans of a stock and their test on past prices into the JSON shapes."""

from collections.abc import Mapping
from dataclasses import asdict

from stock_scanner.api.schemas import (
    HoldingComparisonOut,
    NamedItem,
    PlanFiguresOut,
    PlanInfo,
    PlanLevelOut,
    PlanPeriodOut,
    PlansInfo,
    PlansResponse,
    PlanTestOut,
    PlanTestSummaryOut,
    ReturnFiguresOut,
    SignalCountsOut,
    StockPlanOut,
    StockPlansResponse,
    TradeFiguresOut,
)
from stock_scanner.config import Settings
from stock_scanner.plans.backtest import PlanBacktest, PlanPeriod
from stock_scanner.plans.figures import HoldingComparison, SimulationFigures
from stock_scanner.plans.on_demand import PlanTests, StockPlan, StockPlans
from stock_scanner.plans.texts import (
    EXIT_NAMES,
    LEVEL_NAMES,
    NOT_FITTING_NOTE,
    PLAN_NAMES,
    PLAN_NOTES,
    backtest_notes,
    comparison_text,
    fits_text,
    too_few_text,
)
from stock_scanner.rating import rating_color
from stock_scanner.strategies import Strategy


def plans_info(settings: Settings) -> PlansInfo:
    """Return the names and fixed texts of the plans."""
    min_rating = settings.strategies.min_rating
    return PlansInfo(
        plans=[
            PlanInfo(id=strategy, name=name, test_notes=backtest_notes(strategy, min_rating))
            for strategy, name in PLAN_NAMES.items()
        ],
        levels=[NamedItem(id=level, name=name) for level, name in LEVEL_NAMES.items()],
        exit_reasons=[NamedItem(id=reason, name=name) for reason, name in EXIT_NAMES.items()],
        not_fitting=NOT_FITTING_NOTE,
        notes=PLAN_NOTES,
    )


def stock_plans_response(
    plans: StockPlans,
    tests: Mapping[Strategy, PlanBacktest],
    no_test: str | None,
    settings: Settings,
) -> StockPlansResponse:
    """Return the plans of a stock, each with the test of its rules in short.

    Args:
        plans: The plans of the stock.
        tests: The newest stored tests by strategy; empty if there are none.
        no_test: Why there are none.
        settings: Application settings.
    """
    return StockPlansResponse(
        ticker=plans.ticker,
        scan_date=plans.scan_date,
        old_prices=plans.old_prices,
        no_test=no_test,
        plans=[
            _stock_plan(strategy, entry, tests.get(strategy), settings)
            for strategy, entry in plans.plans.items()
        ],
    )


def plans_response(tests: PlanTests) -> PlansResponse:
    """Return the whole tests of the plans."""
    return PlansResponse(
        created_at=tests.created_at, tests=[_plan_test(test) for test in tests.tests.values()]
    )


def _stock_plan(
    strategy: Strategy, entry: StockPlan, test: PlanBacktest | None, settings: Settings
) -> StockPlanOut:
    plan = entry.plan
    return StockPlanOut(
        strategy=strategy,
        name=PLAN_NAMES[strategy],
        rating=entry.rating,
        color=rating_color(entry.rating, settings.rating.color),
        fits=entry.fits,
        fits_text=fits_text(entry.fits),
        day=plan.day,
        reference_price=plan.reference_price,
        no_plan=plan.no_plan,
        no_plan_text=plan.no_plan_text,
        levels=[
            PlanLevelOut(id=level, name=LEVEL_NAMES[level], **asdict(price))
            for level, price in plan.levels.items()
        ],
        stop_adjustment=plan.stop_adjustment,
        target_at_high=plan.target_at_high,
        max_sessions=plan.max_sessions,
        time_limit_rule=plan.time_limit_rule,
        risk=plan.risk,
        reward=plan.reward,
        reward_to_risk=plan.reward_to_risk,
        test=None if test is None else _test_summary(test),
    )


def _test_summary(test: PlanBacktest) -> PlanTestSummaryOut:
    figures = test.overall.chosen
    return PlanTestSummaryOut(
        first_day=test.first_day,
        as_of=test.as_of,
        holding_sessions=test.holding_sessions,
        tail_share=test.tail_share,
        too_few=too_few_text(test.min_trades),
        notes=backtest_notes(test.strategy, test.min_rating),
        closed=TradeFiguresOut(**asdict(figures.closed)),
        comparison=_comparison(figures.comparison, test),
    )


def _plan_test(test: PlanBacktest) -> PlanTestOut:
    return PlanTestOut(
        strategy=test.strategy,
        name=PLAN_NAMES[test.strategy],
        first_day=test.first_day,
        as_of=test.as_of,
        holding_sessions=test.holding_sessions,
        cost_per_side=test.cost_per_side,
        tail_share=test.tail_share,
        min_trades=test.min_trades,
        min_rating=test.min_rating,
        too_few=too_few_text(test.min_trades),
        overall=_period(test.overall, test),
        years=[_period(period, test) for period in test.years],
        notes=backtest_notes(test.strategy, test.min_rating),
    )


def _period(period: PlanPeriod, test: PlanBacktest) -> PlanPeriodOut:
    return PlanPeriodOut(
        year=period.year,
        chosen=_figures(period.chosen, test),
        any_stock=_figures(period.any_stock, test),
    )


def _figures(figures: SimulationFigures, test: PlanBacktest) -> PlanFiguresOut:
    return PlanFiguresOut(
        counts=SignalCountsOut(**asdict(figures.counts)),
        stocks=figures.stocks,
        entry_days=figures.entry_days,
        closed=TradeFiguresOut(**asdict(figures.closed)),
        open=ReturnFiguresOut(**asdict(figures.open)),
        comparison=_comparison(figures.comparison, test),
    )


def _comparison(comparison: HoldingComparison, test: PlanBacktest) -> HoldingComparisonOut:
    return HoldingComparisonOut(
        text=comparison_text(comparison, test),
        plan=ReturnFiguresOut(**asdict(comparison.plan)),
        holding=ReturnFiguresOut(**asdict(comparison.holding)),
    )
