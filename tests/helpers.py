"""Fakes and builders shared by the tests."""

from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from stock_scanner.prices.provider import BAR_COLUMNS, PriceBatch


def make_bars(closes: Mapping[str, float], **columns: Mapping[str, float]) -> pd.DataFrame:
    """Build bars from {day: close}; other columns can be set per day by keyword."""
    index = pd.DatetimeIndex(list(closes), name="date")
    close = pd.Series(list(closes.values()), index=index, dtype=float)
    frame = pd.DataFrame(
        {
            "open": close - 1,
            "high": close + 2,
            "low": close - 2,
            "close": close,
            "adj_close": close,
            "volume": 1000.0,
            "dividend": 0.0,
            "split_ratio": 0.0,
        }
    )[BAR_COLUMNS]
    for column, values in columns.items():
        for day, value in values.items():
            frame.loc[pd.Timestamp(day), column] = value
    return frame


def weekdays_between(start: date, end: date) -> list[date]:
    """A simple exchange calendar without holidays."""
    return [day.date() for day in pd.bdate_range(start, end)]


@dataclass(frozen=True)
class Request:
    tickers: tuple[str, ...]
    start: date
    end: date


@dataclass
class FakeProvider:
    """Serves hand-made bars and records every request.

    `failures` holds exceptions to raise for the next requests, in order. With
    `ignores_end` it also returns bars after the requested end.
    """

    bars: dict[str, pd.DataFrame]
    failures: Iterable[Exception] = ()
    ignores_end: bool = False
    requests: list[Request] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._failures = deque(self.failures)

    def fetch_daily(self, tickers: Sequence[str], start: date, end: date) -> PriceBatch:
        self.requests.append(Request(tuple(tickers), start, end))
        if self._failures:
            raise self._failures.popleft()
        batch = PriceBatch()
        for ticker in tickers:
            frame = self.bars.get(ticker)
            if frame is not None:
                frame = frame[frame.index >= pd.Timestamp(start)]
                if not self.ignores_end:
                    frame = frame[frame.index <= pd.Timestamp(end)]
            if frame is None or frame.empty:
                batch.errors[ticker] = "not found"
            else:
                batch.bars[ticker] = frame
        return batch
