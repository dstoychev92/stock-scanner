import pytest

from stock_scanner.company.rate_limit import RateLimiter
from tests.company_helpers import FakeClock


def run(limiter: RateLimiter, clock: FakeClock, gaps: list[float]) -> list[float]:
    """Make a call after each of the gaps; return when the calls were allowed."""
    times = []
    for gap in gaps:
        clock.now += gap
        limiter.acquire()
        times.append(clock.now - clock.start)
    return times


def test_calls_wait_only_when_the_minute_is_full() -> None:
    clock = FakeClock()
    limiter = RateLimiter(3, clock=clock, sleep=clock.sleep)
    # The fourth call waits for the first one to be a minute old, the fifth for the second.
    assert run(limiter, clock, [0, 10, 10, 10, 0, 0, 0]) == [0, 10, 20, 60, 70, 80, 120]
    assert clock.sleeps == [30, 10, 10, 40]


@pytest.mark.parametrize("gap", [0.0, 0.3, 1.0, 7.0])
def test_never_more_than_the_limit_in_any_minute(gap: float) -> None:
    clock = FakeClock()
    limiter = RateLimiter(5, clock=clock, sleep=clock.sleep)
    times = run(limiter, clock, [gap] * 40)
    for first, sixth in zip(times, times[5:], strict=False):
        assert sixth - first >= 60 - 1e-6


def test_a_block_holds_the_next_call_back_until_the_reset() -> None:
    clock = FakeClock()
    limiter = RateLimiter(5, clock=clock, sleep=clock.sleep)
    limiter.block_until(clock.now + 25)
    assert run(limiter, clock, [0, 0]) == [25, 25]


def test_no_wait_is_longer_than_a_minute() -> None:
    clock = FakeClock()
    limiter = RateLimiter(1, clock=clock, sleep=clock.sleep)
    limiter.block_until(clock.now + 5000)
    limiter.acquire()
    clock.now -= 5000  # the computer's clock was set back
    limiter.acquire()
    assert clock.sleeps == [60, 60]
