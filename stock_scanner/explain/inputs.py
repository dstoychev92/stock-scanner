"""Builds the document about one stock that a model explains. Pure: it reads and stores nothing.

The document holds only what the model may use, rounded as on the screens. The same scan,
backtest and news always give the same text, so its fingerprint tells whether a stored
explanation still fits. It has no place for anything about the user's holdings.
"""

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from stock_scanner.backtest.regimes import regime_of_day
from stock_scanner.backtest.result import BacktestResult, Regime, Statistic
from stock_scanner.backtest.subjects import (
    BASELINE,
    BENCHMARK,
    Subject,
    SubjectKind,
    band_variant,
    stock_subjects,
)
from stock_scanner.backtest.texts import (
    BACKTEST_NOTES,
    CHECK_SCOPE_NOTE,
    CHECK_TEXTS,
    regime_name,
    subject_name,
    too_few_cases_text,
)
from stock_scanner.backtest.validation import check_rating
from stock_scanner.company.figures import FIGURES, SCOPE_NAMES, SIGN_NAMES, FigureUnit
from stock_scanner.company.provider import NewsItem
from stock_scanner.config import Settings
from stock_scanner.explain.base_rate import BaseRate, base_rate
from stock_scanner.explain.schema import Direction
from stock_scanner.explain.texts import (
    BASE_RATE_NOTE,
    CASE_TEXT,
    STATISTIC_FIELDS,
    STATISTICS_LAYOUT_TEXT,
    SUBJECT_KIND_NAMES,
)
from stock_scanner.history.entry import LoggedExplanation
from stock_scanner.history.outcomes import Outcome, direction_came_true
from stock_scanner.history.recall import PastEntry
from stock_scanner.history.texts import exclusion_text
from stock_scanner.invalidation import InvalidationLevel, invalidation_level
from stock_scanner.market_conditions import (
    COMPONENT_NAMES,
    FigureKind,
    MarketDay,
    figure_descriptions,
)
from stock_scanner.numeric import rounded
from stock_scanner.quality import DatedQuality, FigureScore
from stock_scanner.rating import ENTRY, ENTRY_NAME, VARIANTS, TimingVariant
from stock_scanner.scan import NextEarnings, ScanResult, ScanRow
from stock_scanner.signals.definitions import GROUP_NAMES, SIGNALS
from stock_scanner.signals.engine import DetailKind, detail_descriptions
from stock_scanner.texts import EARNINGS_FLAG, invalidation_text

# The decimals that the screens show.
_PRICE = 2
RATING_DECIMALS = 1
_RETURN = 2
_SHARE = 1
_WHOLE = 0

_MARKET_DECIMALS = {FigureKind.PERCENT: _WHOLE, FigureKind.COUNT: _WHOLE, FigureKind.LEVEL: _PRICE}


@dataclass(frozen=True)
class StockInput:
    """The document about one stock, and what an answer to it is checked against.

    Attributes:
        ticker: Canonical ticker.
        text: The document as JSON text.
        fingerprint: SHA-256 of the text.
        news: The news items in the document by the id they have there.
        base_rates: The base rate per horizon; horizons with too few cases are missing.
        invalidation: The invalidation level; None if there is none.
        buy_ratings: The buy ratings without the news adjustment, not rounded.
    """

    ticker: str
    text: str
    fingerprint: str
    news: dict[str, NewsItem]
    base_rates: dict[int, BaseRate]
    invalidation: InvalidationLevel | None
    buy_ratings: dict[TimingVariant, float]


def build_input(
    scan: ScanResult,
    row: ScanRow,
    backtest: BacktestResult,
    news: Iterable[NewsItem],
    settings: Settings,
    history: Sequence[PastEntry] = (),
) -> StockInput:
    """Build the document about one stock of a scan.

    Args:
        scan: The scan that the stock is in.
        row: The stock.
        backtest: The statistics of past cases.
        news: Stored news items of the stock. Of those not older than `[company.enrich]
            news_days` before the scan date, the newest `[explain] max_news` are used.
        settings: Application settings.
        history: Earlier log entries of the stock, the newest first (`past_entries`).
    """
    timing = {variant: row.ratings[variant].timing for variant in TimingVariant}
    signals = [signal for signal in SIGNALS if signal in row.signals]
    subjects = stock_subjects(row.group_scores, timing, signals, backtest.definition.band_width)
    groups = next(subject for subject in subjects if subject.kind == SubjectKind.GROUPS)
    rates = {
        horizon: rate
        for horizon in settings.backtest.horizons
        if (rate := base_rate(backtest, groups, horizon)) is not None
    }
    level = invalidation_level(row.close, row.signals, row.details, settings.signals)
    items = numbered_news(news, scan.scan_date, settings)
    document = {
        "scan_date": scan.scan_date.isoformat(),
        "ticker": row.ticker,
        "name": row.name,
        "sector": row.sector,
        "close": _number(row.close, _PRICE),
        "ratings": _ratings(row, scan.change_sessions),
        "active_signals": _signals(signals),
        "indicators": _indicators(row.details, settings),
        "invalidation": _invalidation(level),
        "market": _market(scan.market, settings),
        "earnings": _earnings(row.earnings),
        "company_quality": None if row.quality is None else _quality(row.quality),
        "backtest": _backtest(backtest, subjects, scan.market, settings),
        "outlook": {
            "horizons_sessions": settings.backtest.horizons,
            "default_horizon_sessions": settings.backtest.default_horizon,
            "base_rates": [_rate(rate) for rate in rates.values()],
            "base_rate_note": BASE_RATE_NOTE,
        },
        "news": [_news(item_id, item) for item_id, item in items.items()],
        "news_adjustment_limits": {
            "min": settings.explain.adjustment_min,
            "max": settings.explain.adjustment_max,
        },
        "history": [_past_entry(past) for past in history],
    }
    text = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return StockInput(
        ticker=row.ticker,
        text=text,
        fingerprint=hashlib.sha256(text.encode()).hexdigest(),
        news=items,
        base_rates=rates,
        invalidation=level,
        buy_ratings={variant: row.ratings[variant].buy for variant in TimingVariant},
    )


def _number(value: float | None, decimals: int) -> float | int | None:
    if value is None:
        return None
    shown = rounded(value, decimals)
    return shown if decimals else int(shown)


def _percent(fraction: float | None, decimals: int) -> float | None:
    return None if fraction is None else rounded(100 * fraction, decimals)


def _ratings(row: ScanRow, change_sessions: int) -> dict[str, Any]:
    names = {**GROUP_NAMES, ENTRY: ENTRY_NAME}
    quality = None if row.quality is None else row.quality.quality.rating
    return {
        "buy_ratings": [
            {
                "rating": VARIANTS[variant].name,
                "description": VARIANTS[variant].description,
                "buy": _number(rating.buy, RATING_DECIMALS),
                "timing": _number(rating.timing, RATING_DECIMALS),
                "buy_change": _number(rating.buy_change, RATING_DECIMALS),
                "timing_change": _number(rating.timing_change, RATING_DECIMALS),
                "timing_only": rating.timing_only,
            }
            for variant in TimingVariant
            for rating in [row.ratings[variant]]
        ],
        "quality": _number(quality, RATING_DECIMALS),
        "timing_only_reason": row.timing_only_reason,
        "change_sessions": change_sessions,
        "group_scores": {
            names[group]: _number(score, _WHOLE) for group, score in row.group_scores.items()
        },
    }


def _signals(signals: Iterable[str]) -> list[dict[str, str]]:
    return [
        {
            "id": signal.id,
            "name": signal.name,
            "group": GROUP_NAMES[signal.group],
            "description": signal.description,
        }
        for signal in (SIGNALS[name] for name in signals)
    ]


def _indicators(
    details: Mapping[str, float | bool | None], settings: Settings
) -> list[dict[str, Any]]:
    return [
        {
            "name": description.name,
            "value": value if description.kind == DetailKind.FLAG else _number(value, _PRICE),
        }
        for name, description in detail_descriptions(settings.signals).items()
        if (value := details.get(name)) is not None
    ]


def _invalidation(level: InvalidationLevel | None) -> dict[str, Any] | None:
    if level is None:
        return None
    return {
        "level": _number(level.price, _PRICE),
        "taken_from": level.name,
        "meaning": invalidation_text(level.price),
    }


def _market(market: MarketDay, settings: Settings) -> dict[str, Any]:
    return {
        "market_conditions": _number(market.score, _WHOLE),
        "components": {
            COMPONENT_NAMES[name]: _number(score, _WHOLE)
            for name, score in market.components.items()
        },
        "figures": {
            description.name: value
            if description.kind == FigureKind.FLAG
            else _number(value, _MARKET_DECIMALS[description.kind])
            for name, description in figure_descriptions(settings.signals).items()
            if (value := market.figures.get(name)) is not None
        },
        "summary": market.text,
    }


def _earnings(earnings: NextEarnings | None) -> dict[str, Any] | None:
    if earnings is None:
        return None
    return {
        "next_report": earnings.date and earnings.date.isoformat(),
        "sessions_after_scan_date": earnings.sessions,
        EARNINGS_FLAG: earnings.soon,
    }


def _quality(entry: DatedQuality) -> dict[str, Any]:
    quality, periods = entry.quality, entry.periods
    return {
        "rating": _number(quality.rating, RATING_DECIMALS),
        "figures_available": quality.available,
        "figures_total": quality.total,
        "latest_quarter": periods.quarter and periods.quarter.isoformat(),
        "latest_fiscal_year": periods.fiscal_year and periods.fiscal_year.isoformat(),
        "sector_median_price_to_earnings": _number(quality.sector_pe, _PRICE),
        "figures": [
            _figure(name, figure)
            for name in FIGURES
            if (figure := quality.figures.get(name)) is not None and figure.score is not None
        ],
    }


def _figure(name: str, figure: FigureScore) -> dict[str, Any]:
    definition = FIGURES[name]
    value: str | float | None
    unit = "percent"
    if figure.loss:
        value, unit = "loss", "text"
    elif definition.unit == FigureUnit.SIGN:
        value, unit = SIGN_NAMES[figure.value], "text"
    elif definition.unit == FigureUnit.MULTIPLE:
        value, unit = _number(figure.value, _PRICE), "multiple"
    elif definition.unit == FigureUnit.SHARE:
        value = _percent(figure.value, _SHARE)
    else:
        value = _number(figure.value, _SHARE)
    return {
        "name": definition.name,
        "description": definition.description,
        "value": value,
        "unit": unit,
        "score": _number(figure.score, _WHOLE),
        "ranked_among": figure.scope and SCOPE_NAMES[figure.scope],
        "companies_ranked": figure.group_size,
    }


def _backtest(
    backtest: BacktestResult, subjects: Sequence[Subject], market: MarketDay, settings: Settings
) -> dict[str, Any]:
    definition = backtest.definition
    today = regime_of_day(market.score, definition.market_threshold)
    regimes = [Regime.ALL] if today is None else [Regime.ALL, today]
    figures = _statistics(backtest, [BASELINE, BENCHMARK, *subjects], regimes)
    return {
        "as_of": backtest.as_of.isoformat(),
        "how_cases_are_measured": CASE_TEXT,
        "statistics_layout": STATISTICS_LAYOUT_TEXT,
        "statistics_fields": STATISTIC_FIELDS,
        "notes": BACKTEST_NOTES,
        "left_out": too_few_cases_text(definition),
        "benchmark": definition.benchmark,
        "market_regimes": {regime: regime_name(regime, definition) for regime in regimes},
        "todays_market_regime": today,
        "references": [
            {"name": subject_name(subject, definition), "statistics": figures[subject]}
            for subject in (BASELINE, BENCHMARK)
        ],
        "this_stock_today": [
            {
                "kind": _kind_name(subject),
                "name": subject_name(subject, definition),
                "statistics": figures[subject],
            }
            for subject in subjects
        ],
        "rating_checks": [
            {
                "rating": VARIANTS[variant].name,
                "horizon_sessions": horizon,
                "market_regime": regime,
                "result": CHECK_TEXTS[
                    check_rating(
                        backtest,
                        variant,
                        horizon,
                        regime,
                        settings.backtest.validation_threshold,
                    ).outcome
                ],
            }
            for variant in TimingVariant
            for horizon in definition.horizons
            for regime in regimes
        ],
        "rating_checks_scope": CHECK_SCOPE_NOTE,
    }


def _kind_name(subject: Subject) -> str:
    name = SUBJECT_KIND_NAMES[subject.kind]
    if subject.kind == SubjectKind.BAND:
        return f"{name} {VARIANTS[band_variant(subject.key)].name}"
    return name


def _statistics(
    backtest: BacktestResult, subjects: Sequence[Subject], regimes: Sequence[Regime]
) -> dict[Subject, dict[str, Any]]:
    """Return the figures of every subject by horizon and by the given market regimes.

    Those with too few cases are left out entirely, their number included.
    """
    figures: dict[Subject, dict[str, Any]] = {subject: {} for subject in subjects}
    for horizon in backtest.definition.horizons:
        for regime in regimes:
            for statistic in backtest.select(subjects, horizon, regime):
                if statistic.enough_cases:
                    by_regime = figures[statistic.subject].setdefault(str(horizon), {})
                    by_regime[regime] = _figures(statistic, backtest)
    return figures


def _figures(statistic: Statistic, backtest: BacktestResult) -> dict[str, Any]:
    """Return the figures that are known, under the names in `STATISTIC_FIELDS`."""
    summary = statistic.summary
    over_baseline = (
        None if statistic.subject == BASELINE else backtest.mean_over_baseline(statistic)
    )
    values = {
        "cases": summary.cases,
        "stocks": summary.stocks,
        "mean": _percent(summary.mean_return, _RETURN),
        "median": _percent(summary.median_return, _RETURN),
        "vs_baseline": _percent(over_baseline, _RETURN),
        "vs_benchmark": _percent(summary.mean_excess_return, _RETURN),
        "positive": _percent(summary.positive_share, _SHARE),
        "beat_benchmark": _percent(summary.beat_benchmark_share, _SHARE),
        "drop": _percent(summary.mean_drop, _RETURN),
    }
    return {name: value for name, value in values.items() if value is not None}


def _rate(rate: BaseRate) -> dict[str, Any]:
    return {
        "horizon_sessions": rate.horizon,
        "above_percent": rate.percent(Direction.ABOVE),
        "below_percent": rate.percent(Direction.BELOW),
        "cases": rate.cases,
        "past_days": rate.past_days,
        "fallback": rate.fallback,
    }


def _past_entry(past: PastEntry) -> dict[str, Any]:
    entry, written = past.entry, past.entry.explanation
    return {
        "scan_date": entry.scan_date.isoformat(),
        "close": _number(entry.close, _PRICE),
        "buy_ratings": [
            {
                "rating": VARIANTS[variant].name,
                "base": _number(rating.base, RATING_DECIMALS),
                "news_adjustment": entry.adjustment,
                "final": _number(rating.final, RATING_DECIMALS),
            }
            for variant in TimingVariant
            if (rating := entry.ratings.get(variant)) is not None
        ],
        "not_rated_because": [exclusion_text(reason) for reason in entry.exclusion_reasons],
        "active_signals": list(entry.signals),
        "assessment": None if written is None else _past_assessment(written, past.outcome),
    }


def _past_assessment(written: LoggedExplanation, outcome: Outcome | None) -> dict[str, Any]:
    outlook, adjustment = written.content.outlook, written.content.news_adjustment
    return {
        "written_by": written.answered_by or written.model,
        "is_sample": written.is_sample,
        "news_adjustment": {"points": adjustment.points, "reason": adjustment.reason},
        "outlook": {
            "direction": outlook.direction,
            "probability_percent": outlook.probability_percent,
            "horizon_sessions": outlook.horizon_sessions,
            "base_rate": None if outlook.base_rate is None else _rate(outlook.base_rate),
        },
        "outcome": None
        if outcome is None
        else {
            "return_percent": _number(outcome.return_percent, _RETURN),
            "direction_came_true": direction_came_true(outlook.direction, outcome.return_percent),
        },
    }


def numbered_news(
    news: Iterable[NewsItem], scan_date: date, settings: Settings
) -> dict[str, NewsItem]:
    """Return the news items to use by the id they get in the document, newest first.

    Args:
        news: Stored news items of one stock.
        scan_date: The date that is explained.
        settings: How far back items go, and how many are used.
    """
    first_day = scan_date - timedelta(days=settings.company.enrich.news_days)
    recent = sorted(
        (item for item in news if item.published_at.date() >= first_day),
        key=lambda item: (item.published_at, item.provider_id),
        reverse=True,
    )
    return {
        f"N{number}": item
        for number, item in enumerate(recent[: settings.explain.max_news], start=1)
    }


def _news(item_id: str, item: NewsItem) -> dict[str, str]:
    entry = {
        "id": item_id,
        "date": item.published_at.date().isoformat(),
        "headline": item.headline,
        "source": item.source,
        "summary": item.summary,
    }
    return {name: value for name, value in entry.items() if value}
