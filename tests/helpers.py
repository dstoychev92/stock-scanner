"""Fakes and builders shared by the tests."""

from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd
from pydantic import BaseModel

from stock_scanner.config import Settings
from stock_scanner.prices.provider import BAR_COLUMNS, PriceBatch, PriceProviderError, Quote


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
    """Serves hand-made bars and quotes and records every request for bars.

    `failures` holds exceptions to raise for the next requests, in order. With
    `ignores_end` it also returns bars after the requested end.
    """

    bars: dict[str, pd.DataFrame]
    failures: Iterable[Exception] = ()
    ignores_end: bool = False
    requests: list[Request] = field(default_factory=list)
    quotes: Mapping[str, Quote] = field(default_factory=dict)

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

    def fetch_quote(self, ticker: str) -> Quote:
        if ticker not in self.quotes:
            raise PriceProviderError("no quote")
        return self.quotes[ticker]


def bars_from_closes(
    closes: Sequence[float],
    *,
    highs: Mapping[int, float] | None = None,
    lows: Mapping[int, float] | None = None,
    volumes: Mapping[int, float] | None = None,
    start: str = "2020-01-06",
) -> pd.DataFrame:
    """Build raw bars on weekdays from a list of closes. The default start is a Monday.

    High and low equal the close and the volume is 1000, except at the positions
    given in the mappings; negative positions count from the end.
    """
    index = pd.bdate_range(start, periods=len(closes), name="date")
    close = pd.Series(list(closes), index=index, dtype=float)
    frame = pd.DataFrame(
        {
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "adj_close": close,
            "volume": 1000.0,
            "dividend": 0.0,
            "split_ratio": 0.0,
        }
    )[BAR_COLUMNS]
    for column, values in (("high", highs), ("low", lows), ("volume", volumes)):
        for position, value in (values or {}).items():
            frame.iloc[position, frame.columns.get_loc(column)] = value
    return frame


def price_path(first: float, *legs: tuple[float, int]) -> list[float]:
    """Return closes that start at `first` and move in straight legs of (price, bars)."""
    closes = [float(first)]
    for target, count in legs:
        begin = closes[-1]
        closes += [begin + (target - begin) * step / count for step in range(1, count + 1)]
    return closes


def tune(settings: Settings, section: str, **values: object) -> Settings:
    """Return a copy of the settings with values changed in a section such as `signals.trend`."""

    def change(model: BaseModel | dict[str, BaseModel], path: list[str]) -> object:
        if isinstance(model, dict):
            return {**model, path[0]: change(model[path[0]], path[1:])}
        if not path:
            return model.model_copy(update=values)
        child = change(getattr(model, path[0]), path[1:])
        return model.model_copy(update={path[0]: child})

    changed = change(settings, section.split("."))
    assert isinstance(changed, Settings)
    return changed


# The last session of `scan_bars`.
FRIDAY = date(2024, 6, 14)

SMALL_UNIVERSE = {"AAA": "Alpha", "BBB": "Beta", "CCC": "Gamma", "DDD": "Delta"}


def scan_bars() -> dict[str, pd.DataFrame]:
    """300 sessions up to the target session. DDD is too thinly traded to be rated."""
    steady = [100.0 + day for day in range(300)]
    dates = {"start": "2023-04-24"}
    flat = bars_from_closes([50.0] * 300, **dates)
    bars = {
        "AAA": bars_from_closes(steady, **dates),
        "BBB": flat,
        "CCC": flat,
        "DDD": flat.assign(volume=1.0),
        "SPY": bars_from_closes(steady, **dates),
        "^VIX": bars_from_closes([15.0 + day % 10 for day in range(300)], **dates),
    }
    return {
        ticker: raw if ticker == "DDD" else raw.assign(volume=1_000_000.0)
        for ticker, raw in bars.items()
    }


def with_small_universe(settings: Settings, directory: Path) -> Settings:
    """Write the member list of `SMALL_UNIVERSE` and return settings that scan it."""
    members = pd.DataFrame({"ticker": SMALL_UNIVERSE.keys(), "name": SMALL_UNIVERSE.values()})
    members.assign(sector="Tech").to_csv(directory / "small.csv", index=False)
    return tune(settings, "universe", preset="small", presets={"small": ["small"]})
