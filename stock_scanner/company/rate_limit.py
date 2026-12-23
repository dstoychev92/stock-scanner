"""Spreads calls so that a provider's limit per minute is never exceeded."""

import time
from collections import deque
from collections.abc import Callable

WINDOW_SECONDS = 60.0


class RateLimiter:
    """Allows a number of calls in any 60 seconds and waits no longer than needed."""

    def __init__(
        self,
        calls_per_minute: int,
        *,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Start without any call on record.

        Args:
            calls_per_minute: Calls allowed in any 60 seconds.
            clock: Returns the time in seconds since 1970, as in the provider's headers.
            sleep: Called with the seconds to wait.
        """
        self._limit = calls_per_minute
        self._clock = clock
        self._sleep = sleep
        self._calls: deque[float] = deque(maxlen=calls_per_minute)
        self._blocked_until = 0.0

    def acquire(self) -> None:
        """Wait until the next call is allowed and put it on record."""
        allowed_at = self._blocked_until
        if len(self._calls) == self._limit:
            allowed_at = max(allowed_at, self._calls[0] + WINDOW_SECONDS)
        # No wait is ever longer than the window, so more means that the clock was changed.
        wait = min(allowed_at - self._clock(), WINDOW_SECONDS)
        if wait > 0:
            self._sleep(wait)
        self._calls.append(self._clock())

    def block_until(self, reset: float) -> None:
        """Allow no call before `reset`, in seconds since 1970 and at most a minute ahead."""
        self._blocked_until = min(reset, self._clock() + WINDOW_SECONDS)
