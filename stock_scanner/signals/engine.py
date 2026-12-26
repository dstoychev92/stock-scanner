"""Computes the indicators, signals and warning signs of one ticker and of the whole universe."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

import numpy as np
import pandas as pd

from stock_scanner import indicators
from stock_scanner.config import RelativeStrengthSettings, Settings, SignalSettings
from stock_scanner.eligibility import is_eligible
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals import rules
from stock_scanner.signals.definitions import (
    SIGNALS,
    TICKER_SIGNALS,
    TICKER_WARNINGS,
    UNIVERSE_SIGNAL,
    UNIVERSE_WARNING,
    WARNINGS,
    YEAR_LOW_WARNING,
)

DETAIL_COLUMNS = [
    "sma20",
    "sma50",
    "sma200",
    "rsi",
    "macd",
    "macd_signal",
    "obv",
    "swing_low",
    "swing_high",
    "breakout_level",
    "m3_above_zero",
    "low_since_swing_low",
]


class DetailKind(StrEnum):
    """What sort of value a detail is, so that a screen can format it."""

    PRICE = "price"
    NUMBER = "number"
    FLAG = "flag"


@dataclass(frozen=True)
class DetailDescription:
    """What a detail is called and what sort of value it is."""

    name: str
    kind: DetailKind


def detail_descriptions(settings: SignalSettings) -> dict[str, DetailDescription]:
    """Return how each of the `DETAIL_COLUMNS` is described to the user, in their order."""
    descriptions = {
        "sma20": (f"{settings.sma_short}-day average", DetailKind.PRICE),
        "sma50": (f"{settings.sma_medium}-day average", DetailKind.PRICE),
        "sma200": (f"{settings.sma_long}-day average", DetailKind.PRICE),
        "rsi": (f"RSI ({settings.momentum.rsi_sessions} days)", DetailKind.NUMBER),
        "macd": ("MACD line", DetailKind.NUMBER),
        "macd_signal": ("MACD signal line", DetailKind.NUMBER),
        "obv": ("On-balance volume", DetailKind.NUMBER),
        "swing_low": ("Swing low", DetailKind.PRICE),
        "swing_high": ("Swing high", DetailKind.PRICE),
        "breakout_level": ("Breakout level", DetailKind.PRICE),
        "m3_above_zero": ("Latest MACD cross above zero", DetailKind.FLAG),
        "low_since_swing_low": ("Lowest low since the swing low", DetailKind.PRICE),
    }
    return {name: DetailDescription(*descriptions[name]) for name in DETAIL_COLUMNS}


@dataclass(frozen=True)
class SignalFrame:
    """Signals of one ticker over its whole history.

    Attributes:
        active: Boolean, dates x signal ids, without the signal that needs the universe.
        details: Dates x `DETAIL_COLUMNS`. `sma20`, `sma50` and `sma200` are the short,
            medium and long average of the settings. The swing prices are the latest
            confirmed ones. `breakout_level` is the level B1 or B3 refers to on days
            with one of them (B1 if both), else NaN. `m3_above_zero` is NA before the
            first MACD cross. `low_since_swing_low` is the lowest low from the bar of the
            latest confirmed swing low through the day itself.
        warnings: Like `active`, for the warning signs.
    """

    active: pd.DataFrame
    details: pd.DataFrame
    warnings: pd.DataFrame


@dataclass(frozen=True)
class UniverseSignals:
    """Signals of all tickers over the whole history.

    Attributes:
        active: Per signal id a boolean frame, dates x tickers. False where a ticker
            has no bar. Not filtered by eligibility, except for R1.
        eligible: Boolean, dates x tickers: passes the universe filters.
        latest_details: One row per ticker: `last_date` and the detail values there.
        above_sma_medium: Boolean, dates x tickers: close above the medium average.
        above_sma_long: Boolean, dates x tickers: close above the long average.
            Like `active`, these two are not filtered by eligibility.
        warnings: Like `active`, for the warning signs; W7 is the one that knows eligibility. They
            are apart from the signals because no rating may use them.
    """

    active: dict[str, pd.DataFrame]
    eligible: pd.DataFrame
    latest_details: pd.DataFrame
    above_sma_medium: pd.DataFrame
    above_sma_long: pd.DataFrame
    warnings: dict[str, pd.DataFrame]

    @property
    def year_low(self) -> pd.DataFrame:
        """Boolean, dates x tickers: a new 52-week closing low, which the market conditions count.

        Not filtered by eligibility.
        """
        return self.warnings[YEAR_LOW_WARNING]


def compute_signals(bars: pd.DataFrame, settings: Settings) -> SignalFrame:
    """Compute every signal and warning sign of one ticker that needs only its own bars.

    Args:
        bars: Adjusted bars, oldest first, as `adjusted_bars` returns them.
        settings: Application settings.
    """
    config = settings.signals
    close, volume = bars["close"], bars["volume"]

    sma_short = indicators.simple_moving_average(close, config.sma_short)
    sma_medium = indicators.simple_moving_average(close, config.sma_medium)
    sma_long = indicators.simple_moving_average(close, config.sma_long)
    momentum = config.momentum
    rsi = indicators.relative_strength_index(close, momentum.rsi_sessions)
    macd = indicators.macd(close, momentum.macd_fast, momentum.macd_slow, momentum.macd_signal)
    obv = indicators.on_balance_volume(close, volume)
    swing_lows = indicators.confirmed_swing_lows(bars["low"], config.swing_side_bars)
    swing_highs = indicators.confirmed_swing_highs(bars["high"], config.swing_side_bars)

    level = rules.previous_highest_close(close, config.breakout.high_sessions)
    breakout = rules.breakout(close, volume, level, config.breakout)
    latest_breakout = rules.latest_breakout(breakout, level, config.breakout)
    retest = rules.retest(bars, latest_breakout, config.breakout)
    uptrend = rules.uptrend(close, sma_medium, sma_long, config.trend)

    active = pd.DataFrame(
        {
            "T1": uptrend,
            "T2": rules.golden_cross(sma_medium, sma_long, config.trend),
            "T3": rules.structure_turn(close, swing_lows, swing_highs),
            "T4": rules.weekly_uptrend(close, config.trend),
            "B1": breakout,
            "B2": rules.year_high(close, config.breakout),
            "B3": retest,
            "P1": rules.pullback(bars, uptrend, sma_medium, config.pullback),
            "P2": rules.pullback(bars, uptrend, sma_short, config.pullback),
            "M1": rules.oversold_recovery(rsi, momentum),
            "M2": rules.bullish_divergence(rsi, swing_lows, momentum),
            "M3": rules.macd_cross(macd, momentum),
            "V1": rules.obv_high(obv, config.volume),
            "V2": rules.up_volume_dominates(close, volume, config.volume),
        }
    )[TICKER_SIGNALS]
    details = pd.DataFrame(
        {
            "sma20": sma_short,
            "sma50": sma_medium,
            "sma200": sma_long,
            "rsi": rsi,
            "macd": macd["line"],
            "macd_signal": macd["signal"],
            "obv": obv,
            "swing_low": swing_lows["price"],
            "swing_high": swing_highs["price"],
            "breakout_level": level.where(breakout, latest_breakout["level"].where(retest)),
            "m3_above_zero": rules.macd_cross_above_zero(macd),
            "low_since_swing_low": indicators.lowest_since_swing_low(bars["low"], swing_lows),
        }
    )[DETAIL_COLUMNS]
    warnings = pd.DataFrame(
        {
            "W1": rules.downtrend(close, sma_medium, sma_long, config.trend),
            "W2": rules.death_cross(sma_medium, sma_long, config.trend),
            "W3": rules.weekly_downtrend(close, config.trend),
            "W4": rules.breakdown(close, volume, config.breakout),
            "W5": rules.year_low(close, config.breakout),
            "W6": rules.down_volume_dominates(close, volume, config.volume),
        }
    )[TICKER_WARNINGS]
    return SignalFrame(active, details, warnings)


def compute_universe_signals(
    bars_by_ticker: Mapping[str, pd.DataFrame],
    benchmark_bars: pd.DataFrame,
    settings: Settings,
    details_until: date | None = None,
    peers: pd.DataFrame | None = None,
    *,
    ignore_filters: bool = False,
) -> UniverseSignals:
    """Compute all signals and warning signs of all tickers on all dates.

    Args:
        bars_by_ticker: Bars per ticker as `PriceStore.load_many` returns them. Every
            eligible ticker in it takes part in the relative strength ranking.
        benchmark_bars: Bars of the benchmark in the same form.
        settings: Application settings.
        details_until: If given, `latest_details` ignores bars after this day. The
            other results always cover all dates.
        peers: Returns of further stocks that only take part in the ranking, as
            `eligible_returns` gives them.
        ignore_filters: Count every day with a bar as eligible, whatever the universe filters say.
            Only for a stock that is rated on its own: it must not be among others here.
    """
    tickers = list(bars_by_ticker)
    dates = _all_dates(bars_by_ticker)
    shape = (len(dates), len(tickers))
    active = {signal: np.zeros(shape, dtype=bool) for signal in TICKER_SIGNALS}
    warnings = {sign: np.zeros(shape, dtype=bool) for sign in TICKER_WARNINGS}
    eligible = np.zeros(shape, dtype=bool)
    beats_benchmark = np.zeros(shape, dtype=bool)
    trails_benchmark = np.zeros(shape, dtype=bool)
    above_medium = np.zeros(shape, dtype=bool)
    above_long = np.zeros(shape, dtype=bool)
    returns = np.full(shape, np.nan)
    latest: dict[str, list[object]] = {}

    benchmark_close = adjusted_bars(benchmark_bars)["close"]
    strength = settings.signals.relative_strength
    for column, (ticker, raw_bars) in enumerate(bars_by_ticker.items()):
        if raw_bars.empty:
            continue
        bars = adjusted_bars(raw_bars)
        rows = dates.get_indexer(bars.index)
        signals = compute_signals(bars, settings)
        for signal, values in active.items():
            values[rows, column] = signals.active[signal].to_numpy()
        for sign, values in warnings.items():
            values[rows, column] = signals.warnings[sign].to_numpy()
        eligible[rows, column] = (
            True if ignore_filters else is_eligible(bars, settings.universe.filters).to_numpy()
        )
        returns[rows, column] = indicators.return_over(
            bars["close"], strength.rank_sessions
        ).to_numpy()
        own, market = _returns_beside_benchmark(bars["close"], benchmark_close, strength)
        beats_benchmark[rows, column] = own > market
        trails_benchmark[rows, column] = own < market
        close, details = bars["close"], signals.details
        above_medium[rows, column] = (close > details["sma50"]).to_numpy()
        above_long[rows, column] = (close > details["sma200"]).to_numpy()
        known = details if details_until is None else details.loc[: pd.Timestamp(details_until)]
        if not known.empty:
            latest[ticker] = _latest_details(known)

    def frame(values: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(values, index=dates, columns=tickers)

    frames = {signal: frame(values) for signal, values in active.items()}
    ranked = pd.DataFrame(index=dates) if peers is None else peers.reindex(dates)
    all_returns = frame(returns).join(ranked)
    takes_part = frame(eligible).join(ranked.notna())
    frames[UNIVERSE_SIGNAL] = rules.relative_strength(
        all_returns, frame(beats_benchmark).join(ranked.notna()), takes_part, strength
    )[tickers]
    warning_frames = {sign: frame(values) for sign, values in warnings.items()}
    warning_frames[UNIVERSE_WARNING] = rules.relative_weakness(
        all_returns, frame(trails_benchmark).join(ranked.notna()), takes_part, strength
    )[tickers]
    return UniverseSignals(
        active={signal: frames[signal] for signal in SIGNALS},
        eligible=frame(eligible),
        latest_details=pd.DataFrame.from_dict(
            latest, orient="index", columns=["last_date", *DETAIL_COLUMNS]
        )
        .reindex(tickers)
        .astype({"m3_above_zero": "boolean"}),
        above_sma_medium=frame(above_medium),
        above_sma_long=frame(above_long),
        warnings={sign: warning_frames[sign] for sign in WARNINGS},
    )


def eligible_returns(
    bars_by_ticker: Mapping[str, pd.DataFrame], days: Sequence[pd.Timestamp], settings: Settings
) -> pd.DataFrame:
    """Return what the relative strength signal ranks stocks by, for some days only.

    Args:
        bars_by_ticker: Bars per ticker as `PriceStore.load_many` returns them. They may start
            late, but must hold every bar that the universe filters and the return need.
        days: The rows of the result; a day may occur twice.
        settings: Application settings.

    Returns:
        Returns over the ranking period, days x tickers; NaN where a stock is not eligible.
    """
    sessions = settings.signals.relative_strength.rank_sessions
    columns = {}
    for ticker, raw_bars in bars_by_ticker.items():
        bars = adjusted_bars(raw_bars)
        eligible = is_eligible(bars, settings.universe.filters)
        columns[ticker] = (
            indicators.return_over(bars["close"], sessions).where(eligible).reindex(days)
        )
    return pd.DataFrame(columns, index=pd.DatetimeIndex(days), dtype=float)


def _all_dates(bars_by_ticker: Mapping[str, pd.DataFrame]) -> pd.DatetimeIndex:
    dates = pd.DatetimeIndex([], name="date")
    if bars_by_ticker:
        stamps = np.concatenate([bars.index.to_numpy() for bars in bars_by_ticker.values()])
        dates = pd.DatetimeIndex(np.unique(stamps), name="date")
    return dates


def _returns_beside_benchmark(
    close: pd.Series, benchmark_close: pd.Series, settings: RelativeStrengthSettings
) -> tuple[np.ndarray, np.ndarray]:
    """Return the returns of a stock and of the benchmark that are compared.

    Both are between the same two dates: the ticker's own sessions count.
    """
    benchmark = benchmark_close.reindex(close.index)
    sessions = settings.benchmark_sessions
    return (
        indicators.return_over(close, sessions).to_numpy(),
        indicators.return_over(benchmark, sessions).to_numpy(),
    )


def _latest_details(details: pd.DataFrame) -> list[object]:
    return [details.index[-1], *(details[column].iloc[-1] for column in DETAIL_COLUMNS)]
