"""What plans and their test are called, and what every display of them must say."""

from datetime import date

from stock_scanner.numeric import rounded
from stock_scanner.plans.backtest import PlanBacktest, PlanPeriod
from stock_scanner.plans.figures import (
    HoldingComparison,
    ReturnFigures,
    SimulationFigures,
    TradeFigures,
)
from stock_scanner.plans.plan import LevelId, Plan, PlanLevel
from stock_scanner.plans.rule_texts import money, percent
from stock_scanner.plans.simulation import ExitReason
from stock_scanner.strategies import STRATEGIES, Strategy

PLAN_NAMES = {
    Strategy.SHORT_TERM: "Short-term plan",
    Strategy.MEDIUM_TERM: "Medium-term plan",
    Strategy.LONG_TERM: "Long-term plan",
}

LEVEL_NAMES = {
    LevelId.BUY_LIMIT: "Buy limit",
    LevelId.STOP: "Stop-loss",
    LevelId.TARGET: "Sell level",
    LevelId.EXIT_LEVEL: "Exit level",
}

EXIT_NAMES = {
    ExitReason.TARGET: "at the sell level",
    ExitReason.STOP: "at the stop-loss",
    ExitReason.TIME_LIMIT: "at the time limit",
    ExitReason.MOVING_EXIT: "after a close below the exit level",
    ExitReason.OPEN: "still open",
}

ADVICE_NOTE = (
    "These levels follow fixed rules. They are no advice and no forecast, and the app places no "
    "orders."
)
OWN_PRICE_NOTE = (
    "Risk and reward are counted from the last close. The test sets the stop-loss and the sell "
    "level by the same rules from the price paid at the open, so they can differ from those shown."
)
GAP_NOTE = "If the price opens below a stop-loss or an exit level, the loss is larger than shown."
NOT_FITTING_NOTE = "The plan is only what its rules would say about this stock."
PLAN_NOTES = [ADVICE_NOTE, OWN_PRICE_NOTE, GAP_NOTE]

TOGETHER_NOTE = (
    "Stocks bought on the same days move together, so the amount of independent evidence is far "
    "smaller than the number of trades."
)
SURVIVORSHIP_NOTE = (
    "The test uses today's index members. Companies that failed or left the index are missing, "
    "which makes the results look better than they were."
)
INSIDE_DAY_NOTE = (
    "Daily prices do not say what happened first inside a session after its open. If the price "
    "opened beyond a level, the trade was sold at the open. If it reached both the stop-loss and "
    "the sell level later in the session, the stop-loss counts."
)
FILL_NOTE = "A real order may be filled at a worse price than the rules assume."
RISING_YEARS_NOTE = (
    "The test covers about ten years in which prices mostly rose. They are not a forecast."
)
OPEN_TRADES_NOTE = (
    "A trade without a time limit stays open as long as it does well. So the trades of the last "
    "years that have ended are mostly the bad ones; look at the open ones too."
)
BACKTEST_NOTES = [
    TOGETHER_NOTE,
    SURVIVORSHIP_NOTE,
    INSIDE_DAY_NOTE,
    FILL_NOTE,
    RISING_YEARS_NOTE,
]


def fits_text(fits: bool | None) -> str:
    """Return whether the strategy of a plan fits the stock; None for one without a rating."""
    if fits is None:
        return "the stock has no rating in the latest scan"
    return "the strategy fits" if fits else "the strategy does not fit"


def entry_text(strategy: Strategy, min_rating: float) -> str:
    """Return on which days the test of a plan buys, and what that leaves out."""
    return (
        f"The test buys after the days on which the {STRATEGIES[strategy].name.lower()} strategy "
        f"fitted a stock by its signs: the signs part of the rating was at least {min_rating:g}. "
        "Company quality of the past is not known, so the test uses the signs alone."
    )


def backtest_notes(strategy: Strategy, min_rating: float) -> list[str]:
    """Return the notes that every display of the test of a plan must show.

    Args:
        strategy: The strategy of the plan.
        min_rating: The signs rating from which on the test buys.
    """
    open_trades = [OPEN_TRADES_NOTE] if strategy == Strategy.LONG_TERM else []
    return [entry_text(strategy, min_rating), *open_trades, *BACKTEST_NOTES]


def too_few_text(min_trades: int) -> str:
    """Return the mark of figures that are based on too few trades."""
    return f"fewer than {min_trades} trades, too few to judge by"


def plan_lines(plan: Plan) -> list[str]:
    """Return a plan as lines of text, with the notes that belong to it."""
    lines = [
        f"{PLAN_NAMES[plan.strategy]} after the close of {plan.day}, {money(plan.reference_price)}"
    ]
    if plan.no_plan_text is not None:
        return [*lines, plan.no_plan_text, ADVICE_NOTE]
    lines += [_level_line(LEVEL_NAMES[name], level) for name, level in plan.levels.items()]
    if plan.time_limit_rule is not None:
        lines.append(f"Time limit: {plan.max_sessions} sessions. {plan.time_limit_rule}")
    if plan.risk is not None:
        lines.append(f"Risk: {percent(plan.risk)}")
    if plan.reward is not None and plan.reward_to_risk is not None:
        lines.append(
            f"Reward: {percent(plan.reward)}, {rounded(plan.reward_to_risk, 1):.1f} times the risk"
        )
    return lines + PLAN_NOTES


def _level_line(name: str, level: PlanLevel) -> str:
    return f"{name}: {money(level.price)} ({percent(level.change, signed=True)}). {level.rule}"


def backtest_lines(backtest: PlanBacktest) -> list[str]:
    """Return the whole result of a test as lines of text, with its notes."""
    lines = [
        f"{PLAN_NAMES[backtest.strategy]}, tested from {backtest.first_day} to {backtest.as_of}, "
        f"with a cost of {percent(backtest.cost_per_side, decimals=2)} per purchase and per sale"
    ]
    for period in [backtest.overall, *backtest.years]:
        lines += period_lines(period, backtest)
    return lines + backtest_notes(backtest.strategy, backtest.min_rating)


def period_lines(period: PlanPeriod, backtest: PlanBacktest) -> list[str]:
    """Return the figures of one period of a test as lines of text."""
    return [
        "All years" if period.year is None else f"Entered in {period.year}",
        *(f"  {line}" for line in _figure_lines(period.chosen, backtest)),
        "  The same rules in any stock:",
        *(f"    {line}" for line in _figure_lines(period.any_stock, backtest)),
    ]


def _figure_lines(figures: SimulationFigures, backtest: PlanBacktest) -> list[str]:
    counts = figures.counts
    lines = [
        f"Signals: {counts.signals:,}; trades {counts.trades:,}, price ran away "
        f"{counts.ran_away:,}, no plan {counts.no_plan:,}, a trade was open {counts.ignored:,}, "
        f"next session to come {counts.waiting:,}",
    ]
    if not counts.trades:
        return lines
    lines += [
        f"Trades in {figures.stocks:,} stocks, entered on {figures.entry_days:,} days",
        f"Ended: {_returns_text(figures.closed, backtest)}",
        *_closed_lines(figures.closed, backtest),
    ]
    if figures.open.trades:
        lines.append(f"Still open, at the last close: {_returns_text(figures.open, backtest)}")
    comparison = figures.comparison
    if comparison.holding.trades:
        lines += [
            f"Same purchases, by the plan: {_returns_text(comparison.plan, backtest)}",
            f"  {_spread_text(comparison.plan, backtest)}",
            f"Same purchases, just held for {backtest.holding_sessions} sessions: "
            f"{_returns_text(comparison.holding, backtest)}",
            f"  {_spread_text(comparison.holding, backtest)}",
        ]
    return [*lines, comparison_text(comparison, backtest)]


def comparison_text(comparison: HoldingComparison, backtest: PlanBacktest) -> str:
    """Return what the plan did against just holding, on average and at the bad end.

    The sentence names both sides without a verdict, so it holds whichever did better.
    """
    plan, holding = comparison.plan, comparison.holding
    held = f"holding {backtest.holding_sessions} sessions"
    if not holding.trades:
        return f"No purchase is old enough yet to compare the plan with {held}."
    purchases = "1 purchase" if holding.trades == 1 else f"{holding.trades:,} purchases"
    text = (
        f"Over {purchases}, the plan returned "
        f"{percent(plan.mean_return, signed=True, decimals=2)} on average, against "
        f"{percent(holding.mean_return, signed=True, decimals=2)} for {held}. The worst "
        f"{percent(backtest.tail_share, decimals=0)} of the results were at or below "
        f"{percent(plan.low_tail, signed=True)} with the plan, and at or below "
        f"{percent(holding.low_tail, signed=True)} with holding."
    )
    if holding.enough_trades:
        return text
    return f"{text} These are {too_few_text(backtest.min_trades)}."


def _closed_lines(figures: TradeFigures, backtest: PlanBacktest) -> list[str]:
    if not figures.trades:
        return []
    shares = [f"{percent(share)} {EXIT_NAMES[end]}" for end, share in figures.exit_shares.items()]
    held = (
        f"held {rounded(figures.mean_sessions, 1):.1f} sessions on average, "
        f"median {rounded(figures.median_sessions, 1):g}"
    )
    if figures.mean_r is not None:
        held = f"mean {rounded(figures.mean_r, 3):+.3f} times the risk; {held}"
    return [f"  {held}", f"  {', '.join(shares)}", f"  {_spread_text(figures, backtest)}"]


def _spread_text(figures: ReturnFigures, backtest: PlanBacktest) -> str:
    tail = percent(backtest.tail_share, decimals=0)
    return (
        f"worst {percent(figures.worst, signed=True)}, "
        f"best {percent(figures.best, signed=True)}; "
        f"the worst {tail} at or below {percent(figures.low_tail, signed=True)}, the best {tail} "
        f"at or above {percent(figures.high_tail, signed=True)}"
    )


def _returns_text(figures: ReturnFigures, backtest: PlanBacktest) -> str:
    if not figures.trades:
        return "no trades"
    text = (
        f"{figures.trades:,} trades, {percent(figures.gain_share)} with a gain, "
        f"mean {percent(figures.mean_return, signed=True, decimals=2)}, "
        f"median {percent(figures.median_return, signed=True, decimals=2)}"
    )
    if figures.enough_trades:
        return text
    return f"{text} ({too_few_text(backtest.min_trades)})"


def no_plan_tests_text(as_of: date) -> str:
    """Return why the newest stored backtest says nothing about the plans."""
    return (
        f"The stored backtest of {as_of} has no test of the plans: it was made before there was "
        "one, or the test failed. Run a scan to test them."
    )


def plan_tests_failed_text(reason: str) -> str:
    """Return the notice that the plans could not be tested."""
    return f"The plans were not tested on the past prices: {reason}"


def no_bars_text(ticker: str, scan_date: date) -> str:
    """Return why there are no plans for a stock."""
    return f"No prices up to the scan date {scan_date} are cached for {ticker}."


def old_prices_text(ticker: str, day: date, scan_date: date) -> str:
    """Return the warning that the plans of a stock are not from the scan date."""
    return (
        f"The last price of {ticker} is of {day}, before the scan date {scan_date}. These plans "
        "were for the session after that day and are out of date."
    )
