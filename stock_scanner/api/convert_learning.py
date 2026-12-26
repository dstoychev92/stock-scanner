"""Turns the reviews, proposals and versions of what was learned into the JSON shapes."""

from stock_scanner.api.convert_history import adjustment_response
from stock_scanner.api.schemas import (
    ApprovedLessonOut,
    LearningBacktestOut,
    LearningCategoryOut,
    LearningFiguresOut,
    LearningMissOut,
    LearningPartOut,
    LearningResponse,
    LearningReviewOut,
    LearningSideOut,
    LearningSummaryOut,
    LearningYearOut,
    LessonOut,
    LessonProposalOut,
    LessonsVersionOut,
    OwnRecordBandOut,
    OwnRecordOut,
    WeightInEffectOut,
    WeightProposalOut,
    WeightsVersionOut,
)
from stock_scanner.config import Settings
from stock_scanner.learning.lessons import LessonFlag, LessonProposal
from stock_scanner.learning.parts import PartFigures, PartHistory, SideFigures
from stock_scanner.learning.proposals import StoredProposal
from stock_scanner.learning.review import PartReview, Review
from stock_scanner.learning.summary import CATEGORY_NAMES, LearningSummary
from stock_scanner.learning.texts import (
    DECISION_TEXTS,
    LEARNING_NOTES,
    LEARNING_TITLE,
    NO_LESSON_IN_USE_TEXT,
    NO_REVIEW_TEXT,
    VERDICT_NAMES,
    flag_text,
    lesson_basis_text,
    lessons_version_text,
    not_actionable_text,
    part_name,
    part_text,
    period_text,
    summary_text,
    verdict_text,
    weight_proposal_text,
    weights_version_text,
)
from stock_scanner.learning.view import LearningView, RecordView
from stock_scanner.learning.weights import WeightProposal
from stock_scanner.strategies import STRATEGIES


def learning_response(
    view: LearningView, settings: Settings, message: str | None = None
) -> LearningResponse:
    """Return everything about learning from results.

    Args:
        view: What was read.
        settings: The limits of the rules.
        message: What the request changed; None if it only reads.
    """
    review = view.review
    flags = {} if review is None else {flag.lesson_id: flag for flag in review.flags}
    return LearningResponse(
        title=LEARNING_TITLE,
        review=None if review is None else _review(review, settings),
        no_review_text=NO_REVIEW_TEXT if review is None else None,
        weight_proposals=[
            _weight_proposal(stored, stored.content, settings)
            for stored in view.proposals
            if isinstance(stored.content, WeightProposal)
        ],
        lesson_proposals=[
            _lesson_proposal(stored, stored.content, settings)
            for stored in view.proposals
            if isinstance(stored.content, LessonProposal)
        ],
        waiting=view.waiting,
        weights=[
            WeightInEffectOut(
                strategy=own.strategy,
                strategy_name=STRATEGIES[own.strategy].name,
                part=own.part,
                name=part_name(own.strategy, own.part),
                weight=own.weight,
                default=own.default,
            )
            for own in view.weights
        ],
        weights_version=view.weights_version,
        weights_versions=[
            WeightsVersionOut(
                version=shown.version.version,
                created_at=shown.version.created_at,
                proposal_id=shown.version.proposal_id,
                text=weights_version_text(shown.version),
                action=shown.version.action,
                can_be_undone=shown.can_be_undone,
            )
            for shown in view.weights_versions
        ],
        lessons=[
            ApprovedLessonOut(
                id=entry.id,
                approved_at=entry.approved_at,
                content=_lesson(entry.lesson),
                needs_review=_needs_review(flags.get(entry.id)),
                flag_text=None if entry.id not in flags else flag_text(flags[entry.id]),
            )
            for entry in view.lessons
        ],
        no_lessons_text=None if view.lessons else NO_LESSON_IN_USE_TEXT,
        lessons_version=view.lessons_version,
        lessons_versions=[
            LessonsVersionOut(
                version=version.version,
                created_at=version.created_at,
                proposal_id=version.proposal_id,
                text=lessons_version_text(version),
                action=version.action,
            )
            for version in view.lessons_versions
        ],
        own_record=_own_record(view.record),
        next_review=view.next_review,
        next_review_text=view.next_review_text,
        min_cases=settings.learning.min_cases,
        notes=LEARNING_NOTES,
        message=message,
    )


def _needs_review(flag: LessonFlag | None) -> bool:
    return flag is not None and flag.needs_review


def _review(review: Review, settings: Settings) -> LearningReviewOut:
    return LearningReviewOut(
        id=review.id,
        reviewed_at=review.reviewed_at,
        first_day=review.first_day,
        last_day=review.last_day,
        backtest_as_of=review.backtest_as_of,
        weights_version=review.weights_version,
        lessons_version=review.lessons_version,
        text=period_text(review),
        parts=[_part(part, settings) for part in review.parts],
        adjustment=adjustment_response(review.adjustment, settings),
        summary=_summary(review.summary, summary_text(review), settings),
        lessons_text=review.lessons_text,
    )


def _part(part: PartReview, settings: Settings) -> LearningPartOut:
    return LearningPartOut(
        strategy=part.strategy,
        strategy_name=STRATEGIES[part.strategy].name,
        part=part.part,
        name=part_name(part.strategy, part.part),
        horizon=part.horizon,
        weight=part.weight,
        live=_figures(part.live),
        live_dates=part.live.by_date.dates,
        live_judged_difference=part.live.by_date.mean,
        live_standard_error=part.live.by_date.standard_error,
        live_is_clear=part.live.by_date.is_clear(settings.learning),
        backtest=None
        if part.backtest is None
        else _backtest(part.backtest, part.good_years, part.years),
        verdict=part.verdict,
        verdict_name=VERDICT_NAMES[part.verdict],
        verdict_text=verdict_text(part, settings.learning),
        new_weight=part.new_weight,
        text=part_text(part, settings.learning),
    )


def _backtest(history: PartHistory, good_years: int, years: int) -> LearningBacktestOut:
    return LearningBacktestOut(
        overall=_figures(history.overall),
        years=[
            LearningYearOut(year=own.year, figures=_figures(own.figures)) for own in history.years
        ],
        good_years=good_years,
        counted_years=years,
    )


def _figures(figures: PartFigures) -> LearningFiguresOut:
    return LearningFiguresOut(
        on=_side(figures.on), off=_side(figures.off), difference_points=figures.difference
    )


def _side(side: SideFigures) -> LearningSideOut:
    return LearningSideOut(
        cases=side.cases, mean_return_percent=side.mean_return_percent, gain_share=side.gain_share
    )


def _summary(summary: LearningSummary, text: str, settings: Settings) -> LearningSummaryOut:
    return LearningSummaryOut(
        cases=summary.cases,
        true_share=summary.true_share,
        mean_probability=summary.mean_probability,
        text=text,
        categories=[
            LearningCategoryOut(
                kind=own.kind,
                kind_name=CATEGORY_NAMES[own.kind],
                value=own.value,
                name=own.name,
                cases=own.cases,
                true_share=own.true_share,
                mean_probability=own.mean_probability,
                enough_cases=own.cases >= settings.learning.min_cases,
                news_helped=[entry.strategy for entry in own.adjustments if entry.did_better],
                news_did_not_help=[
                    entry.strategy for entry in own.adjustments if entry.did_better is False
                ],
            )
            for own in summary.categories
        ],
        largest_misses=[LearningMissOut(**miss.model_dump()) for miss in summary.largest_misses],
    )


def _decided(stored: StoredProposal, settings: Settings) -> dict[str, object]:
    """Return the fields that all proposals have."""
    decision = stored.decision
    return {
        "id": stored.id,
        "review_id": stored.review_id,
        "actionable": stored.actionable,
        "not_actionable_text": None
        if stored.actionable
        else not_actionable_text(stored, settings.learning),
        "is_waiting": stored.is_waiting,
        "cases": stored.content.fewest_cases,
        "decision": None if decision is None else decision.kind,
        "decision_text": None if decision is None else DECISION_TEXTS[decision.kind],
        "decided_at": None if decision is None else decision.decided_at,
    }


def _weight_proposal(
    stored: StoredProposal, proposal: WeightProposal, settings: Settings
) -> WeightProposalOut:
    return WeightProposalOut(
        **_decided(stored, settings),
        text=weight_proposal_text(proposal, settings.learning),
        strategy=proposal.strategy,
        strategy_name=STRATEGIES[proposal.strategy].name,
        part=proposal.part,
        name=part_name(proposal.strategy, proposal.part),
        old_weight=proposal.old_weight,
        new_weight=proposal.new_weight,
    )


def _lesson_proposal(
    stored: StoredProposal, lesson: LessonProposal, settings: Settings
) -> LessonProposalOut:
    return LessonProposalOut(
        **_decided(stored, settings),
        text=lesson.text,
        is_sample=lesson.is_sample,
        content=_lesson(lesson),
    )


def _lesson(lesson: LessonProposal) -> LessonOut:
    return LessonOut(
        category=lesson.kind,
        category_name=CATEGORY_NAMES[lesson.kind],
        value=lesson.value,
        value_name=lesson.value_name,
        lesson=lesson.text,
        why=lesson.why,
        cases=lesson.cases,
        true_share=lesson.true_share,
        mean_probability=lesson.mean_probability,
        basis=lesson_basis_text(lesson),
    )


def _own_record(view: RecordView) -> OwnRecordOut:
    bands = () if view.record is None else view.record.bands
    return OwnRecordOut(
        as_of=view.as_of,
        given=view.record is not None,
        text=view.text,
        bands=[
            OwnRecordBandOut(
                horizon_sessions=band.horizon,
                lower=band.lower,
                upper=band.upper,
                cases=band.cases,
                came_true=band.came_true,
            )
            for band in bands
        ],
    )
