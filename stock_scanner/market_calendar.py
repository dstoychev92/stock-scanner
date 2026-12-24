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
        moment = _aware(datetime.now(UTC) if now is None else now)
        closes = self._calendar.closes
        settled = closes[closes + self._close_buffer <= moment]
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

    def session_closing_after(self, moment: datetime) -> date:
        """Return the first session that closes after a moment.

        The close of that session is the first one that can reflect what became known then.

        Raises:
            ValueError: If `moment` has no time zone.
        """
        closes = self._calendar.closes
        return closes.index[closes.searchsorted(_aware(moment), side="right")].date()

    def session_open_at(self, moment: datetime) -> date:
        """Return the session that a price seen at a moment is from: the last one that opened.

        Raises:
            ValueError: If `moment` has no time zone.
        """
        opens = self._calendar.opens
        return opens.index[opens.searchsorted(_aware(moment), side="right") - 1].date()

    def is_session(self, day: date) -> bool:
        """Return whether the exchange trades on `day`."""
        return self._calendar.is_session(pd.Timestamp(day))


def _aware(moment: datetime) -> pd.Timestamp:
    if moment.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return pd.Timestamp(moment)
