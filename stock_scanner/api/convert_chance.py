"""Turns the chance of gain, its model and its check into their JSON shapes."""

from collections.abc import Sequence
from datetime import date, datetime

from stock_scanner.api.convert_figures import (
    counts_response,
    figures_response,
    missing_response,
)
from stock_scanner.api.schemas import (
    BaseBreakoutsOut,
    ChanceBandOut,
    ChanceCheckOut,
    ChanceContributionOut,
    ChanceFeatureInfo,
    ChanceFitOut,
    ChanceFitsOut,
    ChanceHalfOut,
    ChanceInfo,
    ChanceJudgementOut,
    ChanceOut,
    ChanceReasonsOut,
    ChanceResponse,
    ChanceScoreOut,
    ChanceScoringOut,
    ChanceYearOut,
    DescribedName,
    FigureTextOut,
    FitHorizonOut,
    FollowingReturnsOut,
    GroupReturnsOut,
    HorizonChanceOut,
    StockChanceResponse,
    TimeSpanInfo,
    YearReturnsOut,
)
from stock_scanner.backtest.texts import PAST_NOTE
from stock_scanner.chance.base_breakout import FollowingReturns, GroupReturns
from stock_scanner.chance.check import HorizonCheck, Judgement
from stock_scanner.chance.features import feature_registry
from stock_scanner.chance.fit import ChanceModel, is_due, is_usable, next_fit
from stock_scanner.chance.horizons import TimeSpan, horizons_by_span
from stock_scanner.chance.score import (
    ChanceReasons,
    StockChance,
    chance_reasons,
    chances_by_span,
)
from stock_scanner.chance.texts import (
    BASE_BREAKOUT_TITLE,
    BASE_NAME,
    BASE_TEXT,
    CHANCE_NAME,
    CHANCE_NOTES,
    CHANCE_TEXT,
    CONFIRMED_NAME,
    CONTRIBUTIONS_NAME,
    CONTRIBUTIONS_TEXT,
    EDGE_NAME,
    EVIDENCE_NOTE,
    FITS_TEXT,
    FITS_TITLE,
    GROUP_NAMES,
    HALVES_TEXT,
    LOGGED_CHANCES_NAME,
    NO_SPAN_NAME,
    NO_SPAN_TEXT,
    NOT_CONFIRMED_NAME,
    SCORING_TEXT,
    SCORING_TITLE,
    SPAN_FIELD_NAME,
    SPAN_FIELD_TEXT,
    SPAN_NAMES,
    base_breakout_text,
    chance_text,
    check_figure_texts,
    check_text,
    evidence_text,
    failed_texts,
    next_fit_text,
    no_chance_text,
    scoring_notes,
    span_text,
)
from stock_scanner.config import Settings
from stock_scanner.track_record.chances import ChanceHalf, ChanceScore, ChanceScoring
from stock_scanner.track_record.texts import FEW_CASES_MARK, few_cases_text


def chance_info(settings: Settings) -> ChanceInfo:
    """Return the names and fixed texts of the chance of gain."""
    return ChanceInfo(
        name=CHANCE_NAME,
        description=CHANCE_TEXT,
        span=DescribedName(name=SPAN_FIELD_NAME, description=SPAN_FIELD_TEXT),
        no_span=DescribedName(name=NO_SPAN_NAME, description=NO_SPAN_TEXT),
        base=DescribedName(name=BASE_NAME, description=BASE_TEXT),
        edge=EDGE_NAME,
        contributions=DescribedName(name=CONTRIBUTIONS_NAME, description=CONTRIBUTIONS_TEXT),
        confirmed=CONFIRMED_NAME,
        not_confirmed=NOT_CONFIRMED_NAME,
        spans=[
            TimeSpanInfo(
                id=span,
                name=SPAN_NAMES[span],
                description=span_text(span, settings.chance),
                horizon=horizon,
            )
            for span, horizon in horizons_by_span(settings.chance).items()
        ],
        features=[
            ChanceFeatureInfo(
                id=entry.id, name=entry.name, description=entry.description, unit=entry.unit
            )
            for entry in feature_registry(settings).values()
        ],
        figures=[
            FigureTextOut(id=figure, name=name, description=description)
            for figure, (name, description) in check_figure_texts(settings.chance).items()
        ],
        too_few_cases=DescribedName(
            name=FEW_CASES_MARK, description=few_cases_text(settings.backtest.min_cases)
        ),
        notes=CHANCE_NOTES,
    )


def chance_out(chance: StockChance | None) -> ChanceOut | None:
    """Return the chance of gain of a stock; None without one."""
    if chance is None:
        return None
    return ChanceOut(
        span=chance.span,
        span_name=NO_SPAN_NAME if chance.span is None else SPAN_NAMES[chance.span],
        horizons=[
            HorizonChanceOut(
                span=span,
                horizon=entry.horizon,
                chance=entry.chance,
                base=entry.base,
                edge=entry.edge,
                confirmed=entry.confirmed,
            )
            for span, entry in chances_by_span(chance).items()
        ],
    )


def stock_chance_response(
    ticker: str,
    scan_date: date,
    chance: StockChance | None,
    model: ChanceModel | None,
    settings: Settings,
    *,
    passes_filters: bool,
) -> StockChanceResponse:
    """Return what the chance of a stock is made of, or why it has none.

    Args:
        ticker: The stock.
        scan_date: The date of the scan.
        chance: Its chance in that scan.
        model: The model that the chance comes from; the newest one if there is no chance.
        settings: Application settings.
        passes_filters: Whether the stock passes the universe filters in that scan.
    """
    if chance is None or model is None:
        preset = settings.universe.preset if model is None else model.preset
        empty = no_chance_text(model, preset, settings, passes_filters=passes_filters)
        return StockChanceResponse(
            ticker=ticker,
            scan_date=scan_date,
            evidence=EVIDENCE_NOTE,
            fitted_at=None,
            fitted_to=None,
            chance=None,
            empty=empty,
            reasons=[],
        )
    reasons = {entry.horizon: entry for entry in chance_reasons(model, chance)}
    return StockChanceResponse(
        ticker=ticker,
        scan_date=scan_date,
        evidence=evidence_text(model),
        fitted_at=model.fitted_at,
        fitted_to=model.as_of,
        chance=chance_out(chance),
        empty=None,
        reasons=[
            _reasons(
                span,
                reasons[entry.horizon],
                chance_text(span, entry, model.check(entry.horizon)),
                check_text(model.check(entry.horizon), settings.chance),
            )
            for span, entry in chances_by_span(chance).items()
        ],
    )


def _reasons(span: TimeSpan, reasons: ChanceReasons, text: str, check: str) -> ChanceReasonsOut:
    return ChanceReasonsOut(
        span=span,
        horizon=reasons.horizon,
        sentence=text,
        check=check,
        start=reasons.start,
        contributions=[
            ChanceContributionOut(
                feature=entry.feature,
                value=entry.value,
                lower=entry.lower,
                upper=entry.upper,
                points=entry.points,
            )
            for entry in reasons.contributions
        ],
    )


def chance_response(
    model: ChanceModel,
    fits: Sequence[ChanceModel],
    scoring: ChanceScoring,
    settings: Settings,
    moment: datetime,
) -> ChanceResponse:
    """Return the model in use, its check on later years, and what came of the logged chances.

    Args:
        model: The newest stored model.
        fits: All models of its preset, the newest first.
        scoring: The logged chances against what happened.
        settings: Application settings.
        moment: The current time.
    """
    return ChanceResponse(
        evidence=evidence_text(model),
        fitted_at=model.fitted_at,
        first_date=model.first_date,
        fitted_to=model.as_of,
        preset=model.preset,
        in_use=is_usable(model, model.preset, settings),
        refit_due=is_due(model, model.preset, settings, moment),
        next_fit_at=next_fit(model, settings),
        next_fit=next_fit_text(model, settings, moment),
        notes=CHANCE_NOTES,
        horizons=[
            _check(span, check, model, settings)
            for span, check in zip(TimeSpan, model.checks, strict=True)
        ],
        fits=ChanceFitsOut(
            name=FITS_TITLE, description=FITS_TEXT, items=[_fit(entry) for entry in fits]
        ),
        scoring=_scoring(scoring, settings),
        base_breakouts=BaseBreakoutsOut(
            title=BASE_BREAKOUT_TITLE,
            description=base_breakout_text(settings),
            note=PAST_NOTE,
            groups=[_group(entry) for entry in model.base_breakouts],
        ),
    )


def _fit(model: ChanceModel) -> ChanceFitOut:
    return ChanceFitOut(
        id=model.id,
        fitted_at=model.fitted_at,
        fitted_to=model.as_of,
        horizons=[
            FitHorizonOut(
                span=span,
                horizon=check.horizon,
                confirmed=check.confirmed,
                skill=None if check.pooled is None else check.pooled.skill,
                within_day_auc=None if check.pooled is None else check.pooled.within_day_auc,
            )
            for span, check in zip(TimeSpan, model.checks, strict=True)
        ],
    )


def _scoring(scoring: ChanceScoring, settings: Settings) -> ChanceScoringOut:
    spans = {horizon: span for span, horizon in horizons_by_span(settings.chance).items()}
    return ChanceScoringOut(
        name=SCORING_TITLE,
        description=SCORING_TEXT,
        halves=HALVES_TEXT,
        too_few_cases=few_cases_text(scoring.min_cases),
        counts=counts_response(scoring.counts),
        missing=missing_response(scoring.counts, LOGGED_CHANCES_NAME, settings),
        horizons=[_score(spans[entry.horizon], entry, settings) for entry in scoring.horizons],
        notes=scoring_notes(scoring),
    )


def _score(span: TimeSpan, score: ChanceScore, settings: Settings) -> ChanceScoreOut:
    return ChanceScoreOut(
        span=span,
        name=SPAN_NAMES[span],
        horizon=score.horizon,
        counts=counts_response(score.counts),
        chances=figures_response(score.chances),
        normal=figures_response(score.normal),
        upper=_half(score.upper),
        lower=_half(score.lower),
        missing=missing_response(score.counts, LOGGED_CHANCES_NAME, settings),
    )


def _half(half: ChanceHalf) -> ChanceHalfOut:
    return ChanceHalfOut(
        cases=half.cases, gain_share=half.gain_share, enough_cases=half.enough_cases
    )


def _check(
    span: TimeSpan, check: HorizonCheck, model: ChanceModel, settings: Settings
) -> ChanceCheckOut:
    card = model.scorecard(check.horizon)
    return ChanceCheckOut(
        span=span,
        name=SPAN_NAMES[span],
        horizon=check.horizon,
        confirmed=check.confirmed,
        sentence=check_text(check, settings.chance),
        failed=failed_texts(check, settings.chance),
        base=card.base,
        fitted_cases=card.cases,
        separate_periods=check.separate_periods,
        skilled_years=check.skilled_years,
        separated_years=check.separated_years,
        ranked_years=check.ranked_years,
        pooled=None if check.pooled is None else _judgement(check.pooled),
        years=[
            ChanceYearOut(
                year=entry.year,
                training_cases=entry.training_cases,
                reference=entry.reference,
                judgement=_judgement(entry.judgement),
            )
            for entry in check.years
        ],
        bands=[
            ChanceBandOut(
                lower=band.lower,
                upper=band.upper,
                cases=band.cases,
                mean_chance=band.mean_chance,
                gain_share=band.gain_share,
            )
            for band in check.bands
        ],
    )


def _judgement(judgement: Judgement) -> ChanceJudgementOut:
    low, middle, high = judgement.spread
    return ChanceJudgementOut(
        cases=judgement.cases,
        stocks=judgement.stocks,
        sessions=judgement.sessions,
        gain_share=judgement.gain_share,
        brier=judgement.brier,
        reference_brier=judgement.reference_brier,
        skill=judgement.skill,
        auc=judgement.auc,
        within_day_auc=judgement.within_day_auc,
        top_share=judgement.top_share,
        bottom_share=judgement.bottom_share,
        lowest_chance=low,
        middle_chance=middle,
        highest_chance=high,
    )


def _group(entry: GroupReturns) -> GroupReturnsOut:
    return GroupReturnsOut(
        group=entry.group,
        name=GROUP_NAMES[entry.group],
        horizon=entry.horizon,
        total=_following(entry.total),
        years=[
            YearReturnsOut(year=year, returns=_following(returns))
            for year, returns in entry.years.items()
        ],
    )


def _following(returns: FollowingReturns) -> FollowingReturnsOut:
    return FollowingReturnsOut(
        cases=returns.cases,
        stocks=returns.stocks,
        sessions=returns.sessions,
        gain_share=returns.gain_share,
        mean_return=returns.mean_return,
        median_return=returns.median_return,
        enough_cases=returns.enough_cases,
    )
