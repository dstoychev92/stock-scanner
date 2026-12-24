"""The reaction figures against numbers worked out by hand."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from stock_scanner.check.inputs import choose_news
from stock_scanner.check.reaction import (
    MissingFigure,
    Reaction,
    by_news_session,
    measure_reaction,
)
from stock_scanner.config import Settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.adjust import adjusted_bars
from tests.check_helpers import story
from tests.helpers import make_bars, tune

NEW_YORK = ZoneInfo("America/New_York")
THURSDAY, FRIDAY = date(2024, 6, 13), date(2024, 6, 14)

# 2024-06-19 is a holiday.
STOCK = {
    "2024-06-10": 98.0,
    "2024-06-11": 99.0,
    "2024-06-12": 100.0,
    "2024-06-13": 110.0,
    "2024-06-14": 99.0,
    "2024-06-17": 105.0,
    "2024-06-18": 121.0,
    "2024-06-20": 128.7,
}
VOLUMES = {
    "2024-06-10": 1000.0,
    "2024-06-11": 2000.0,
    "2024-06-12": 3000.0,
    "2024-06-13": 5000.0,
}
BENCHMARK = {
    "2024-06-10": 198.0,
    "2024-06-11": 199.0,
    "2024-06-12": 200.0,
    "2024-06-13": 202.0,
    "2024-06-14": 200.0,
    "2024-06-17": 204.0,
    "2024-06-18": 206.04,
    "2024-06-20": 210.0,
}


@pytest.fixture
def three(settings: Settings) -> Settings:
    """Settings that compare the volume with three sessions, so that it can be done by hand."""
    return tune(settings, "check", volume_sessions=3)


def measured(
    settings: Settings,
    session: date = THURSDAY,
    stock: pd.DataFrame | None = None,
    benchmark: pd.DataFrame | None = None,
) -> Reaction:
    stock = make_bars(STOCK, volume=VOLUMES) if stock is None else stock
    benchmark = make_bars(BENCHMARK) if benchmark is None else benchmark
    calendar = MarketCalendar(settings.market)
    return measure_reaction(
        session,
        ["N1"],
        1,
        adjusted_bars(stock),
        adjusted_bars(benchmark),
        calendar,
        settings.check,
    )


def without(bars: dict[str, float], *days: str) -> pd.DataFrame:
    return make_bars({day: close for day, close in bars.items() if day not in days})


def until(bars: dict[str, float], last: str) -> pd.DataFrame:
    return make_bars({day: close for day, close in bars.items() if day <= last})


def test_the_figures_of_a_session(three: Settings) -> None:
    reaction = measured(three)
    first, following = reaction.first_day, reaction.following
    # 110 / 100, 202 / 200 and the difference.
    assert (first.start, first.end) == (date(2024, 6, 12), THURSDAY)
    assert first.stock == pytest.approx(0.10)
    assert first.benchmark == pytest.approx(0.01)
    assert first.difference == pytest.approx(0.09)
    # The three sessions after it: 121 / 110 and 206.04 / 202.
    assert (following.start, following.end) == (THURSDAY, date(2024, 6, 18))
    assert following.stock == pytest.approx(0.10)
    assert following.benchmark == pytest.approx(0.02)
    assert following.difference == pytest.approx(0.08)
    # 5000 against the mean of 1000, 2000 and 3000, without the session itself.
    assert reaction.volume_ratio == pytest.approx(2.5)
    assert (first.missing, following.missing, reaction.volume_missing) == (None, None, None)


def test_a_holiday_is_no_session(three: Settings) -> None:
    following = measured(three, FRIDAY).following
    # Monday, Tuesday and Thursday, because Wednesday is a holiday: 128.7 / 99.
    assert following.end == date(2024, 6, 20)
    assert following.stock == pytest.approx(0.30)


def test_the_number_of_sessions_is_a_setting(three: Settings) -> None:
    following = measured(tune(three, "check", reaction_sessions=1)).following
    assert following.end == FRIDAY
    assert following.stock == pytest.approx(-0.10)


def test_unfinished_sessions_give_no_figure(three: Settings) -> None:
    stock, benchmark = until(STOCK, "2024-06-17"), until(BENCHMARK, "2024-06-17")
    reaction = measured(three, stock=stock, benchmark=benchmark)
    assert reaction.first_day.stock == pytest.approx(0.10)
    following = reaction.following
    assert (following.stock, following.benchmark, following.difference) == (None, None, None)
    assert following.missing == MissingFigure.NOT_FINISHED

    # News after the last finished session: nothing is known at all.
    later = measured(three, date(2024, 6, 18), stock, benchmark)
    assert later.first_day.missing == MissingFigure.NOT_FINISHED
    assert later.following.missing == MissingFigure.NOT_FINISHED
    assert (later.volume_ratio, later.volume_missing) == (None, MissingFigure.NOT_FINISHED)


@pytest.mark.parametrize(
    ("day", "first", "following", "volume"),
    [
        ("2024-06-12", MissingFigure.NO_PRICE, None, MissingFigure.NO_VOLUME),
        (
            "2024-06-13",
            MissingFigure.NO_PRICE,
            MissingFigure.NO_PRICE,
            MissingFigure.NO_PRICE,
        ),
        ("2024-06-18", None, MissingFigure.NO_PRICE, None),
        # Not one of the sessions that the figures are measured between.
        ("2024-06-14", None, None, None),
    ],
)
def test_a_missing_bar(
    three: Settings,
    day: str,
    first: MissingFigure | None,
    following: MissingFigure | None,
    volume: MissingFigure | None,
) -> None:
    reaction = measured(three, stock=without(STOCK, day))
    assert reaction.first_day.missing == first
    assert (reaction.first_day.stock is None) == (first is not None)
    assert reaction.following.missing == following
    assert (reaction.following.stock is None) == (following is not None)
    assert reaction.volume_missing == volume


def test_a_missing_bar_of_the_benchmark(three: Settings) -> None:
    first = measured(three, benchmark=without(BENCHMARK, "2024-06-12")).first_day
    assert first.stock == pytest.approx(0.10)
    assert (first.benchmark, first.difference) == (None, None)
    assert first.missing == MissingFigure.NO_BENCHMARK_PRICE


def test_too_few_sessions_for_the_volume(settings: Settings) -> None:
    reaction = measured(settings)
    assert (reaction.volume_ratio, reaction.volume_missing) == (None, MissingFigure.NO_VOLUME)


def test_a_split_and_a_dividend_between_the_sessions(three: Settings) -> None:
    # A split 2:1 on the news session. The source gives the closes and volumes before it as if
    # it had happened already; the stock really traded at 200 the day before. A dividend of
    # 1 on the same day lowers the adjusted closes before it by 1 in 100.
    days = ("2024-06-10", "2024-06-11", "2024-06-12")
    stock = make_bars(
        STOCK,
        volume=VOLUMES,
        split_ratio={"2024-06-13": 2.0},
        dividend={"2024-06-13": 1.0},
        adj_close={day: STOCK[day] * 0.99 for day in days},
    )
    adjusted = adjusted_bars(stock)
    assert adjusted["raw_close"].loc["2024-06-12"] == pytest.approx(200.0)
    reaction = measured(three, stock=stock)
    assert reaction.first_day.stock == pytest.approx(110 / 99 - 1)
    assert reaction.volume_ratio == pytest.approx(2.5)


@pytest.mark.parametrize(
    ("published", "session"),
    [
        pytest.param("2024-06-13 08:00", THURSDAY, id="before the open"),
        pytest.param("2024-06-13 12:00", THURSDAY, id="during the session"),
        pytest.param("2024-06-13 15:59", THURSDAY, id="a minute before the close"),
        pytest.param("2024-06-13 16:00", FRIDAY, id="at the close"),
        pytest.param("2024-06-13 18:00", FRIDAY, id="after the close"),
        pytest.param("2024-06-14 18:00", date(2024, 6, 17), id="Friday evening"),
        pytest.param("2024-06-15 12:00", date(2024, 6, 17), id="weekend"),
        pytest.param("2024-06-19 12:00", date(2024, 6, 20), id="holiday"),
        pytest.param("2024-07-03 12:59", date(2024, 7, 3), id="before an early close"),
        pytest.param("2024-07-03 14:00", date(2024, 7, 5), id="after an early close"),
    ],
)
def test_the_news_session(settings: Settings, published: str, session: date) -> None:
    moment = datetime.fromisoformat(published).replace(tzinfo=NEW_YORK).astimezone(UTC)
    item = story(1, moment.strftime("%Y-%m-%d %H:%M"))
    assert list(by_news_session([item], MarketCalendar(settings.market))) == [session]


def test_items_of_one_session_share_a_row(settings: Settings) -> None:
    evening = story(1, "2024-06-12 22:00")
    noon = story(2, "2024-06-13 16:00")
    next_day = story(3, "2024-06-14 12:00")
    sessions = by_news_session([evening, next_day, noon], MarketCalendar(settings.market))
    assert list(sessions.items()) == [(FRIDAY, [next_day]), (THURSDAY, [noon, evening])]

    news = choose_news(sessions, 40)
    assert news.ids == {FRIDAY: ["N1"], THURSDAY: ["N2", "N3"]}
    assert [item.provider_id for item in news.items.values()] == [3, 2, 1]
    assert news.left_out == 0


def test_a_busy_session_does_not_crowd_out_the_others(settings: Settings) -> None:
    busy = [story(number, f"2024-06-14 1{number}:00") for number in range(1, 6)]
    quiet = [story(8, "2024-06-13 12:00"), story(9, "2024-06-12 12:00")]
    news = choose_news(by_news_session([*busy, *quiet], MarketCalendar(settings.market)), 4)
    assert [item.provider_id for item in news.items.values()] == [5, 4, 8, 9]
    assert news.ids == {
        FRIDAY: ["N1", "N2"],
        THURSDAY: ["N3"],
        date(2024, 6, 12): ["N4"],
    }
    assert news.counts[FRIDAY] == 5
    assert news.left_out == 3

    # A session whose items are all left out still has its row.
    fewer = choose_news(by_news_session([*busy, *quiet], MarketCalendar(settings.market)), 1)
    assert fewer.ids[THURSDAY] == []
    assert fewer.left_out == 6
