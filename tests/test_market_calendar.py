from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from stock_scanner.config import Settings
from stock_scanner.market_calendar import MarketCalendar

NEW_YORK = ZoneInfo("America/New_York")
SOFIA = ZoneInfo("Europe/Sofia")


@pytest.fixture
def calendar(settings: Settings) -> MarketCalendar:
    return MarketCalendar(settings.market.model_copy(update={"close_buffer_minutes": 60}))


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Wednesday 2024-06-12, regular close at 16:00
        pytest.param("2024-06-12 08:00", date(2024, 6, 11), id="before the open"),
        pytest.param("2024-06-12 12:00", date(2024, 6, 11), id="during the session"),
        pytest.param("2024-06-12 16:30", date(2024, 6, 11), id="inside the buffer"),
        pytest.param("2024-06-12 17:00", date(2024, 6, 12), id="after the buffer"),
        pytest.param("2024-06-15 12:00", date(2024, 6, 14), id="Saturday"),
        pytest.param("2024-07-04 20:00", date(2024, 7, 3), id="holiday"),
        # The day after Thanksgiving closes at 13:00
        pytest.param("2024-11-29 13:30", date(2024, 11, 27), id="early close, in the buffer"),
        pytest.param("2024-11-29 14:00", date(2024, 11, 29), id="early close, after the buffer"),
    ],
)
def test_latest_closed_session(calendar: MarketCalendar, now: str, expected: date) -> None:
    moment = datetime.fromisoformat(now).replace(tzinfo=NEW_YORK)
    assert calendar.latest_closed_session(moment) == expected


def test_other_time_zones_give_the_same_answer(calendar: MarketCalendar) -> None:
    # 00:30 on Thursday in Sofia is 17:30 on Wednesday in New York.
    moment = datetime(2024, 6, 13, 0, 30, tzinfo=SOFIA)
    assert calendar.latest_closed_session(moment) == date(2024, 6, 12)


def test_naive_datetime_is_rejected(calendar: MarketCalendar) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        calendar.latest_closed_session(datetime(2024, 6, 12, 12, 0))


def test_sessions(calendar: MarketCalendar) -> None:
    assert calendar.sessions_between(date(2024, 7, 3), date(2024, 7, 8)) == [
        date(2024, 7, 3),
        date(2024, 7, 5),
        date(2024, 7, 8),
    ]
    assert calendar.is_session(date(2024, 7, 5))
    assert not calendar.is_session(date(2024, 7, 4))


def test_counting_sessions(calendar: MarketCalendar) -> None:
    # Over Independence Day and a weekend: 3, 5, 8 and 9 July are sessions.
    assert calendar.session_after(date(2024, 7, 2), 1) == date(2024, 7, 3)
    assert calendar.session_after(date(2024, 7, 2), 4) == date(2024, 7, 9)
    assert calendar.session_before(date(2024, 7, 9), 4) == date(2024, 7, 2)
    # From a day without trading.
    assert calendar.session_after(date(2024, 7, 6), 1) == date(2024, 7, 8)
    assert calendar.session_before(date(2024, 7, 6), 1) == date(2024, 7, 5)


def test_session_close(calendar: MarketCalendar) -> None:
    assert calendar.session_close(date(2024, 7, 5)) == datetime(2024, 7, 5, 20, tzinfo=UTC)
    # The day after Thanksgiving closes at 13:00.
    assert calendar.session_close(date(2024, 11, 29)) == datetime(2024, 11, 29, 18, tzinfo=UTC)
    with pytest.raises(KeyError):
        calendar.session_close(date(2024, 7, 4))


def test_the_session_that_closes_after_a_moment(calendar: MarketCalendar) -> None:
    def session(moment: str) -> date:
        return calendar.session_closing_after(
            datetime.fromisoformat(moment).replace(tzinfo=NEW_YORK)
        )

    assert session("2024-06-12 15:59") == date(2024, 6, 12)
    # The buffer after the close plays no part here.
    assert session("2024-06-12 16:00") == date(2024, 6, 13)
    assert session("2024-06-14 20:00") == date(2024, 6, 17)
    assert session("2024-11-29 13:00") == date(2024, 12, 2)


def test_the_session_that_opened_by_a_moment(calendar: MarketCalendar) -> None:
    def session(moment: str) -> date:
        return calendar.session_open_at(datetime.fromisoformat(moment).replace(tzinfo=NEW_YORK))

    assert session("2024-06-12 09:29") == date(2024, 6, 11)
    assert session("2024-06-12 09:30") == date(2024, 6, 12)
    assert session("2024-06-12 20:00") == date(2024, 6, 12)
    assert session("2024-06-15 12:00") == date(2024, 6, 14)


def test_a_time_without_a_zone_is_refused(calendar: MarketCalendar) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        calendar.session_closing_after(datetime(2024, 6, 12, 12, 0))
