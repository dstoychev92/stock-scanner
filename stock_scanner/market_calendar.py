"""Trading sessions of the exchange. The only module that knows its calendar."""

from datetime import UTC, date, datetime, timedelta

import exchange_calendars
import pandas as pd

from stock_scanner.config import MarketSettings


class MarketCalendar:
    """Sessions and closing times of one exchange."""

    def __init__(self, settings: MarketSettings) -> None:
        """Load the calendar named in the settings."""
        self._calendar = exchange_calendars.get_calendar(settings.calendar)
        self._close_buffer = timedelta(minutes=settings.close_buffer_minutes)

    def latest_closed_session(self, now: datetime | None = None) -> date:
        """Return the most recent session whose close plus the buffer has passed.

        Args:
            now: Timezone-aware moment to judge from; the current time if omitted.

        Raises:
            ValueError: If `now` has no time zone.
        """
        moment = datetime.now(UTC) if now is None else now
        if moment.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        closes = self._calendar.closes
        settled = closes[closes + self._close_buffer <= pd.Timestamp(moment)]
        return settled.index[-1].date()

    def sessions_between(self, start: date, end: date) -> list[date]:
        """Return all sessions from `start` to `end`, both inclusive."""
        sessions = self._calendar.sessions_in_range(pd.Timestamp(start), pd.Timestamp(end))
        return [session.date() for session in sessions]

    def next_session(self, day: date) -> date:
        """Return the first session after `day`."""
        following = pd.Timestamp(day) + timedelta(days=1)
        return self._calendar.date_to_session(following, direction="next").date()

    def session_after(self, day: date, count: int) -> date:
        """Return the `count`-th session after `day`: 1 for the next one."""
        sessions = self._calendar.sessions
        return sessions[sessions.searchsorted(pd.Timestamp(day), side="right") + count - 1].date()

    def session_before(self, day: date, count: int) -> date:
        """Return the `count`-th session before `day`: 1 for the last one."""
        sessions = self._calendar.sessions
        return sessions[sessions.searchsorted(pd.Timestamp(day), side="left") - count].date()

    def session_close(self, session: date) -> datetime:
        """Return when a session closes, in UTC; on a half day that is earlier.

        Raises:
            KeyError: If the exchange does not trade on that day.
        """
        return self._calendar.closes[pd.Timestamp(session)].to_pydatetime()

    def is_session(self, day: date) -> bool:
        """Return whether the exchange trades on `day`."""
        return self._calendar.is_session(pd.Timestamp(day))
