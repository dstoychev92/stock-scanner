"""The simulation of the plans on hand-made bars, one case per rule, and its figures."""

from collections.abc import Sequence

import numpy as np
import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.plans.backtest import PlanBacktest, backtest_plan, trading_bars
from stock_scanner.plans.figures import simulation_figures
from stock_scanner.plans.simulation import (
    TRADE_COLUMNS,
    ExitReason,
    SignalOutcome,
    Simulation,
    simulate,
)
from stock_scanner.plans.texts import (
    BACKTEST_NOTES,
    OPEN_TRADES_NOTE,
    backtest_lines,
    backtest_notes,
    comparison_text,
)
from stock_scanner.strategies import Strategy
from tests.helpers import bars_from_closes, tune
from tests.plan_helpers import QUIET, Bar, ohlc, signal_on

SHORT, MEDIUM, LONG = Strategy
SIGNAL = 19  # the last of twenty quiet bars


@pytest.fixture
def free(settings: Settings) -> Settings:
    """The rules without costs, so that the prices can be read off the returns."""
    return tune(settings, "plans", cost_per_side=0.0)


def run(strategy: Strategy, bars: pd.DataFrame, settings: Settings, *signals: int) -> Simulation:
    return simulate(strategy, {"AAA": bars}, {"it": signal_on(bars, *signals)}, settings)["it"]


def short_trade(settings: Settings, *after: Bar) -> pd.Series:
    """Return the only trade after a signal on the last quiet bar, followed by some bars."""
    trades = run(SHORT, ohlc([*[QUIET] * 20, *after]), settings, SIGNAL).trades
    assert len(trades) == 1
    return trades.iloc[0]


# An entry at 100 has its stop at 98.50 and its target at 103; the risk is 1.50.
@pytest.mark.parametrize(
    ("after", "exit_price", "reason", "sessions"),
    [
        # The stop is touched, on the second session.
        ([QUIET, (100, 101, 98.5, 100)], 98.5, ExitReason.STOP, 2),
        # The open is below the stop already.
        ([QUIET, (95, 96, 94, 95)], 95, ExitReason.STOP, 2),
        # The target is touched.
        ([QUIET, (101, 103, 100, 102)], 103, ExitReason.TARGET, 2),
        # The open is above the target already.
        ([QUIET, (105, 106, 104, 105)], 105, ExitReason.TARGET, 2),
        # Both in one session after an open between them: the stop counts.
        ([QUIET, (100, 104, 98, 103)], 98.5, ExitReason.STOP, 2),
        # The open comes first: above or at the target it is sold there, whatever follows.
        ([QUIET, (105, 106, 98, 105)], 105, ExitReason.TARGET, 2),
        ([QUIET, (103, 104, 98, 99)], 103, ExitReason.TARGET, 2),
        # And below the stop it is sold there, although the target is reached later.
        ([QUIET, (95, 104, 94, 103)], 95, ExitReason.STOP, 2),
        # The session of the entry counts.
        ([(100, 101, 98, 99)], 98.5, ExitReason.STOP, 1),
        ([(100, 104, 99, 103)], 103, ExitReason.TARGET, 1),
        # The time limit: the close of the tenth session, the entry counted as the first.
        (
            [*[QUIET] * 9, (100, 102, 99, 101.5), (100, 104, 90, 100)],
            101.5,
            ExitReason.TIME_LIMIT,
            10,
        ),
        # A stop on the last session comes before the time limit.
        ([*[QUIET] * 9, (100, 102, 98, 101.5)], 98.5, ExitReason.STOP, 10),
        # The prices end.
        ([QUIET, (100, 102, 99, 101)], 101, ExitReason.OPEN, 2),
    ],
)
def test_how_a_trade_ends(
    free: Settings, after: list[Bar], exit_price: float, reason: ExitReason, sessions: int
) -> None:
    trade = short_trade(free, *after)
    assert (trade["entry"], trade["stop"], trade["target"]) == pytest.approx((100, 98.5, 103))
    assert trade["exit"] == pytest.approx(exit_price)
    assert trade["reason"] == reason
    assert trade["sessions"] == sessions
    assert trade["return"] == pytest.approx(exit_price / 100 - 1)
    assert trade["r_multiple"] == pytest.approx((exit_price - 100) / 1.5)


def test_levels_are_set_from_the_price_paid(free: Settings) -> None:
    # Entered at 101: the stop of 98.50 is 2.5 away, the target 5 above the entry.
    trade = short_trade(free, (101, 101.5, 100, 101), (101, 106, 100, 105))
    assert (trade["entry"], trade["stop"], trade["target"]) == pytest.approx((101, 98.5, 106))
    # Entered below the stop of the plan: exactly the smallest risk counts.
    gap = short_trade(free, (98, 99, 97, 98))
    assert (gap["entry"], gap["stop"]) == pytest.approx((98, 98 * 0.985))


def test_no_entry_above_the_buy_limit(free: Settings) -> None:
    at_limit = ohlc([*[QUIET] * 20, (102, 103, 101, 102)])
    assert run(SHORT, at_limit, free, SIGNAL).trades["entry"].to_list() == [102]
    above = run(SHORT, ohlc([*[QUIET] * 20, (102.01, 103, 99, 100)]), free, SIGNAL)
    assert above.trades.empty
    assert above.signals["outcome"].to_list() == [SignalOutcome.RAN_AWAY]


def test_costs_are_taken_twice(settings: Settings) -> None:
    settings = tune(settings, "plans", cost_per_side=0.01)
    trade = short_trade(settings, (100, 104, 99, 103))
    # Paid 101, received 103 x 0.99 = 101.97.
    assert trade["return"] == pytest.approx(101.97 / 101 - 1)
    assert trade["r_multiple"] == pytest.approx(0.97 / 1.5)
    assert (trade["entry"], trade["exit"]) == pytest.approx((100, 103))


def test_one_trade_at_a_time(free: Settings) -> None:
    # Bought on bar 20 and sold on bar 22.
    bars = ohlc([*[QUIET] * 22, (100, 104, 99, 100), *[QUIET] * 3])
    result = run(SHORT, bars, free, 19, 20, 21, 22, 25)
    assert result.signals["outcome"].to_list() == [
        SignalOutcome.TRADE,
        SignalOutcome.IGNORED,
        SignalOutcome.IGNORED,
        SignalOutcome.TRADE,  # the day of the sale counts again
        SignalOutcome.IGNORED,  # the second trade is still open
    ]
    assert result.trades["signal_day"].to_list() == [bars.index[19], bars.index[22]]
    assert result.trades["entry_day"].to_list() == [bars.index[20], bars.index[23]]
    assert result.trades["exit_day"].to_list() == [bars.index[22], bars.index[25]]


def test_signals_without_a_trade(free: Settings) -> None:
    bars = ohlc([QUIET] * 20)
    # Too short a history on bar 3, and nothing after the last bar yet.
    outcomes = run(SHORT, bars, free, 3, 19).signals["outcome"].to_list()
    assert outcomes == [SignalOutcome.NO_PLAN, SignalOutcome.WAITING]


def test_signals_on_days_without_a_bar_are_left_out(free: Settings) -> None:
    bars = ohlc([QUIET] * 25)
    everywhere = signal_on(bars, *range(25))
    fewer = bars.drop(bars.index[[17, 18]])
    result = simulate(SHORT, {"AAA": fewer}, {"it": everywhere}, free)["it"]
    assert len(result.signals) == 23


def test_medium_term_trade(free: Settings) -> None:
    # Stop 97 and target 109, as nothing supports the price: see the test of the plan.
    quiet = [QUIET] * 60
    for last, price, reason in (
        ((100, 101, 97, 100), 97, ExitReason.STOP),
        ((100, 109, 99, 100), 109, ExitReason.TARGET),
    ):
        trade = run(MEDIUM, ohlc([*quiet, last]), free, 59).trades.iloc[0]
        assert (trade["exit"], trade["reason"]) == (pytest.approx(price), reason)
    limit = run(MEDIUM, ohlc([QUIET] * 125), free, 59).trades.iloc[0]
    assert (limit["reason"], limit["sessions"]) == (ExitReason.TIME_LIMIT, 60)


def test_moving_exit_is_sold_at_the_next_open(free: Settings) -> None:
    quiet = [QUIET] * 200
    low = (99, 99, 90, 97.5)
    # The average of 200 closes hardly moves, so the exit level stays near 97. A low of 90 or a
    # close of 97.50 ends nothing, a close of 96 does: 0.97 x (199 x 100 - 2.5 + 96) / 200.
    bars = ohlc([*quiet, low, (97, 98, 95, 96), (93, 99, 92, 98), *[QUIET] * 3])
    trade = run(LONG, bars, free, 199).trades.iloc[0]
    assert trade["entry"] == 99
    assert (trade["exit"], trade["reason"]) == (93, ExitReason.MOVING_EXIT)
    assert trade["exit_day"] == bars.index[202]
    assert trade["sessions"] == 3
    assert np.isnan([trade["stop"], trade["target"], trade["r_multiple"]]).all()
    # The close below the level is the last bar: the sale is still to come.
    unsold = run(LONG, bars.iloc[:202], free, 199).trades.iloc[0]
    assert (unsold["exit"], unsold["reason"]) == (96, ExitReason.OPEN)


def test_moving_exit_can_follow_the_session_of_the_entry(free: Settings) -> None:
    bars = ohlc([*[QUIET] * 200, (99, 99, 95, 96), (95, 96, 94, 95)])
    trade = run(LONG, bars, free, 199).trades.iloc[0]
    assert (trade["exit"], trade["sessions"]) == (95, 2)


def test_exit_level_moves_with_the_average(free: Settings) -> None:
    # The price climbs to 130 and stays: the average follows, and a close of 110, far above the
    # entry, is below the level in the end.
    bars = ohlc([*[QUIET] * 200, *[(130, 131, 129, 130)] * 200, (110, 111, 109, 110), QUIET])
    trades = run(LONG, bars, free, 199).trades
    assert trades.empty  # 130 is above the buy limit
    bars.iloc[200, bars.columns.get_loc("open")] = 101
    trade = run(LONG, bars, free, 199).trades.iloc[0]
    assert trade["exit_day"] == bars.index[401]
    assert (trade["entry"], trade["exit"]) == (101, 100)


def test_simulation_agrees_with_a_plain_loop(settings: Settings) -> None:
    """Replay every trade of a random walk session by session."""
    random = np.random.default_rng(5)
    closes = 100 * np.exp(np.cumsum(random.normal(0.0003, 0.02, 1500)))
    opens = closes * (1 + random.normal(0, 0.01, 1500))
    highs = np.maximum(opens, closes) * (1 + random.uniform(0, 0.01, 1500))
    lows = np.minimum(opens, closes) * (1 - random.uniform(0, 0.01, 1500))
    bars = ohlc(list(zip(opens, highs, lows, closes, strict=True)))
    seen: set[ExitReason] = set()
    for strategy, limit in ((SHORT, 10), (MEDIUM, 60)):
        trades = run(strategy, bars, settings, *range(1500)).trades
        free_from = bars.index[0]
        for trade in trades.itertuples():
            assert trade.signal_day >= free_from
            free_from = trade.exit_day
            window = bars.loc[trade.entry_day :].iloc[:limit]
            expected = (bars["close"].iloc[-1], ExitReason.OPEN)
            for number, bar in enumerate(window.itertuples(), start=1):
                if bar.open <= trade.stop:
                    expected = (bar.open, ExitReason.STOP)
                elif bar.open >= trade.target:
                    expected = (bar.open, ExitReason.TARGET)
                elif bar.low <= trade.stop:
                    expected = (trade.stop, ExitReason.STOP)
                elif bar.high >= trade.target:
                    expected = (trade.target, ExitReason.TARGET)
                elif number == limit:
                    expected = (bar.close, ExitReason.TIME_LIMIT)
                else:
                    continue
                assert bar.Index == trade.exit_day
                break
            assert trade.exit == pytest.approx(expected[0])
            assert trade.reason == expected[1]
            seen.add(trade.reason)
    assert seen >= {ExitReason.STOP, ExitReason.TARGET, ExitReason.TIME_LIMIT}


# Figures


def made_up(rows: Sequence[tuple[str, str, str, int, float, float, float]]) -> Simulation:
    """Trades from (ticker, entry day, reason, sessions, return, multiple of risk, holding)."""
    trades = pd.DataFrame(
        rows,
        columns=[
            "ticker",
            "entry_day",
            "reason",
            "sessions",
            "return",
            "r_multiple",
            "holding_return",
        ],
    ).assign(entry_day=lambda frame: pd.to_datetime(frame["entry_day"]))
    outcomes = [*[SignalOutcome.TRADE] * len(rows), 1, 2, 2, 3, 3, 3, 4]
    signals = pd.DataFrame({"year": 2020, "outcome": outcomes})
    return Simulation(trades.reindex(columns=TRADE_COLUMNS), signals)


def test_figures_by_hand(settings: Settings) -> None:
    simulation = made_up(
        [
            ("AAA", "2020-01-02", ExitReason.TARGET, 3, 0.10, 2.0, 0.04),
            ("AAA", "2020-02-03", ExitReason.STOP, 1, -0.05, -1.0, 0.06),
            ("BBB", "2020-02-03", ExitReason.STOP, 2, -0.02, -1.0, -0.10),
            ("BBB", "2020-03-02", ExitReason.TIME_LIMIT, 10, 0.01, 0.2, np.nan),
            ("CCC", "2020-03-02", ExitReason.OPEN, 5, 0.30, 4.0, 0.20),
        ]
    )
    figures = simulation_figures(simulation, settings.plans)
    counts = figures.counts
    assert (counts.signals, counts.trades) == (12, 5)
    assert (counts.ran_away, counts.no_plan, counts.ignored, counts.waiting) == (1, 2, 3, 1)
    assert (figures.stocks, figures.entry_days) == (3, 3)

    closed = figures.closed
    assert closed.trades == 4
    assert not closed.enough_trades
    assert closed.gain_share == 0.5
    assert closed.mean_return == pytest.approx(0.01)
    assert closed.median_return == pytest.approx(-0.005)
    assert closed.mean_r == pytest.approx(0.05)
    assert (closed.mean_sessions, closed.median_sessions) == (4, 2.5)
    assert closed.exit_shares == {
        ExitReason.TARGET: 0.25,
        ExitReason.STOP: 0.5,
        ExitReason.TIME_LIMIT: 0.25,
    }
    assert (closed.worst, closed.best) == (-0.05, 0.10)
    # Between the sorted returns -5%, -2%, +1%, +10%: 0.05 x 3 steps from each end.
    assert closed.low_tail == pytest.approx(-0.05 + 0.15 * 0.03)
    assert closed.high_tail == pytest.approx(0.10 - 0.15 * 0.09)

    assert (figures.open.trades, figures.open.mean_return) == (1, pytest.approx(0.30))
    comparison = figures.comparison
    # The fourth trade is left out on both sides, the open one counts at the last close.
    assert (comparison.plan.trades, comparison.holding.trades) == (4, 4)
    assert comparison.plan.mean_return == pytest.approx((0.10 - 0.05 - 0.02 + 0.30) / 4)
    assert comparison.holding.mean_return == pytest.approx(0.05)
    assert comparison.holding.median_return == pytest.approx(0.05)
    assert comparison.holding.gain_share == 0.75
    # Sorted, holding returned -10%, 4%, 6%, 20% and the plan -5%, -2%, 10%, 30%.
    holding, plan = comparison.holding, comparison.plan
    assert (holding.worst, holding.best) == (-0.10, 0.20)
    assert holding.low_tail == pytest.approx(-0.10 + 0.15 * 0.14)
    assert holding.high_tail == pytest.approx(0.20 - 0.15 * 0.14)
    assert (plan.worst, plan.best) == (-0.05, 0.30)
    assert plan.low_tail == pytest.approx(-0.05 + 0.15 * 0.03)


def test_enough_trades(settings: Settings) -> None:
    row = ("AAA", "2020-01-02", ExitReason.TARGET, 3, 0.10, 2.0, 0.04)
    assert not simulation_figures(made_up([row] * 29), settings.plans).closed.enough_trades
    assert simulation_figures(made_up([row] * 30), settings.plans).closed.enough_trades


def test_just_holding_is_the_same_purchase_without_levels(settings: Settings) -> None:
    settings = tune(settings, "plans", cost_per_side=0.01)
    after = [(100, 104, 99, 103), *[QUIET] * 8, (100, 121, 99, 120), QUIET]
    trade = short_trade(settings, *after)
    assert trade["sessions"] == 1
    # Bought at 100, sold at the close of the tenth session.
    assert trade["holding_return"] == pytest.approx(120 * 0.99 / 101 - 1)
    assert np.isnan(short_trade(settings, *after[:9])["holding_return"])


# The second trade of AAA is made after bar 21. The true ranges of 5 (bar 20) and of 4 (bar 21,
# from the close of 103 before) have raised the average range of 2, so the stop is further away.
SECOND_RISK = (100 - (99 - 0.25 * (((2 * 13 + 5) / 14) * 13 + 4) / 14)) / 100


@pytest.fixture
def two_years(free: Settings) -> PlanBacktest:
    """AAA has two trades after its signals, BBB is only in the comparison with any stock."""
    # Bar 19 is the last session of 2020 and the entry follows in 2021.
    after = [(100, 104, 99, 103), QUIET, (100, 101, 98, 99), QUIET]
    bars = ohlc([*[QUIET] * 20, *after], start="2020-12-04")
    assert bars.index[19].year == 2020
    assert bars.index[20].year == 2021
    signal = pd.DataFrame({"AAA": False, "BBB": False}, index=bars.index)
    signal.iloc[[10, 19, 21], 0] = True
    eligible = pd.DataFrame({"AAA": True, "BBB": True}, index=bars.index)
    eligible.iloc[:17] = False
    return backtest_plan(SHORT, {"AAA": bars, "BBB": bars}, signal, eligible, free)


def test_backtest_against_any_stock_and_per_year(two_years: PlanBacktest) -> None:
    result = two_years
    assert result.holding_sessions == 10
    chosen, any_stock = result.overall.chosen, result.overall.any_stock
    # The signal on bar 10 is on a day without eligibility.
    assert (chosen.counts.signals, chosen.counts.trades) == (2, 2)
    assert chosen.closed.mean_return == pytest.approx((0.03 - SECOND_RISK) / 2)
    # In any stock: the signal of bar 17 is held from bar 18 to the target on bar 20, that of
    # bar 20 from bar 21 to the stop on bar 22, that of bar 22 is open; the same in both stocks.
    assert any_stock.counts.signals == 14
    assert any_stock.counts.trades == 6
    assert any_stock.counts.ignored == 8
    assert (any_stock.closed.trades, any_stock.open.trades) == (4, 2)
    assert any_stock.stocks == 2

    assert [period.year for period in result.years] == [2020, 2021]
    first, second = result.years
    assert first.chosen.counts.signals == 0
    assert first.chosen.closed.mean_return is None
    assert first.any_stock.counts.trades == 2
    # The signal on the last day of 2020 belongs to the year of its entry.
    assert second.chosen.counts.trades == 2
    assert second.any_stock.counts.trades == 4


def test_counts_add_up(settings: Settings) -> None:
    random = np.random.default_rng(1)
    closes = 100 * np.exp(np.cumsum(random.normal(0, 0.03, 600)))
    bars = trading_bars({"AAA": bars_from_closes(closes)}, pd.Timestamp("2022-01-31").date())
    assert bars["AAA"].index[-1] == pd.Timestamp("2022-01-31")
    signal = pd.DataFrame(random.random((600, 1)) < 0.5, columns=["AAA"]).set_index(
        bars_from_closes(closes).index
    )
    everything = pd.DataFrame(True, index=signal.index, columns=signal.columns)
    for strategy in Strategy:
        result = backtest_plan(strategy, bars, signal, everything, settings)
        assert result == backtest_plan(strategy, bars, signal, everything, settings)
        for period in (result.overall, *result.years):
            for figures in (period.chosen, period.any_stock):
                counts = figures.counts
                assert counts.signals == (
                    counts.trades
                    + counts.ran_away
                    + counts.no_plan
                    + counts.ignored
                    + counts.waiting
                )
                assert counts.trades == figures.closed.trades + figures.open.trades
        for name in ("signals", "trades", "ignored"):
            total = getattr(result.overall.chosen.counts, name)
            assert total == sum(getattr(year.chosen.counts, name) for year in result.years)


def test_backtest_of_nothing(settings: Settings) -> None:
    empty = pd.DataFrame(index=pd.DatetimeIndex([]), dtype=bool)
    result = backtest_plan(SHORT, {}, empty, empty, settings)
    assert result.as_of is result.first_day is None
    assert result.overall.chosen.counts.signals == 0
    assert result.years == ()
    assert backtest_lines(result)


def test_backtest_as_text(two_years: PlanBacktest) -> None:
    lines = backtest_lines(two_years)
    assert (
        "  Signals: 2; trades 2, price ran away 0, no plan 0, a trade was open 0, "
        "next session to come 0" in lines
    )
    assert (
        "  Ended: 2 trades, 50.0% with a gain, mean +0.71%, median +0.71% "
        "(fewer than 30 trades, too few to judge by)"
    ) in lines
    assert "    50.0% at the sell level, 50.0% at the stop-loss" in lines
    assert "Entered in 2021" in lines
    assert "  No purchase is old enough yet to compare the plan with holding 10 sessions." in lines
    assert lines[-len(BACKTEST_NOTES) :] == BACKTEST_NOTES
    assert OPEN_TRADES_NOTE in backtest_notes(LONG, 60)


def test_comparison_as_a_sentence(settings: Settings, two_years: PlanBacktest) -> None:
    def sentence(trades: int, plan: float, holding: float) -> str:
        row = ("AAA", "2020-01-02", ExitReason.TIME_LIMIT, 10, plan, 1.0, holding)
        figures = simulation_figures(made_up([row] * trades), settings.plans)
        return comparison_text(figures.comparison, two_years)

    assert sentence(1200, 0.0107, 0.0305) == (
        "Over 1,200 purchases, the plan returned +1.07% on average, against +3.05% for holding "
        "10 sessions. The worst 5% of the results were at or below +1.1% with the plan, and at or "
        "below +3.1% with holding."
    )
    assert "the plan returned +2.00% on average, against -1.00%" in sentence(30, 0.02, -0.01)
    assert "too few" not in sentence(30, 0.02, -0.01)
    few = sentence(1, -0.02, 0.01)
    assert few.startswith("Over 1 purchase, the plan returned -2.00% on average")
    assert few.endswith("These are fewer than 30 trades, too few to judge by.")
