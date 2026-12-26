"""Makes a review and stores it: the code part, then the lessons.

The code part needs no model. Lessons are the third and last place where an AI model is asked,
through the same interface as the explanations.
"""

import logging
from collections.abc import Sequence
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime

from stock_scanner.api_keys import ApiKeyError
from stock_scanner.config import Settings
from stock_scanner.explain.ask import ask_model
from stock_scanner.explain.cost import reaches_limit, usage_cost
from stock_scanner.explain.provider import ExplanationRequest
from stock_scanner.explain.selection import SAMPLE_PROVIDER, ModelFactory, SelectedModel
from stock_scanner.history.entry import Track
from stock_scanner.learning.lesson_prompt import (
    LESSON_PROMPT_VERSION,
    lesson_document,
    lesson_prompt,
)
from stock_scanner.learning.lesson_sample import sample_lessons
from stock_scanner.learning.lesson_schema import lessons_schema
from stock_scanner.learning.lessons import LessonProposal, checked_lessons
from stock_scanner.learning.parts import (
    BacktestParts,
    first_live_day,
    live_entries,
    outcomes_known_on,
)
from stock_scanner.learning.review import Review, is_due, make_review
from stock_scanner.learning.summary import LearningSummary
from stock_scanner.learning.texts import (
    LESSONS_NOT_WANTED_TEXT,
    LESSONS_OFF_TEXT,
    SAMPLE_LESSONS_TEXT,
    lessons_cap_text,
    lessons_failed_text,
    lessons_no_key_text,
    lessons_proposed_text,
    too_few_outlooks_text,
)
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.learning_store import LearningStore, LessonAnswerRecord

logger = logging.getLogger(__name__)

# In the log of requests, in the place of a ticker.
_LOG_NAME = "Lessons"


def review_is_due(settings: Settings, moment: datetime) -> bool:
    """Return whether a scan run has to make a review now; see `is_due`."""
    with closing(LearningStore(settings.storage.app_db)) as store:
        last = store.newest_counted_review_time()
    has_outcomes = False
    if last is None:
        with closing(HistoryStore(settings.storage.app_db)) as log:
            known = outcomes_known_on(moment.astimezone(UTC).date(), log.outcomes())
            entries = live_entries(log.rated_entries(Track.MAIN)) if known else []
            has_outcomes = first_live_day(entries, known) is not None
    return is_due(last, has_outcomes, settings, moment)


def store_review(
    settings: Settings, backtest: BacktestParts, explain: ModelFactory | None, moment: datetime
) -> Review:
    """Make the review of a moment, store it with its proposals and return it.

    Args:
        settings: The settings in effect (`settings_in_effect`).
        backtest: The figures of the parts on past prices (`backtest_parts`).
        explain: Creates the model that is asked for lessons; None to ask for none.
        moment: The current time.
    """
    with (
        closing(LearningStore(settings.storage.app_db)) as store,
        closing(HistoryStore(settings.storage.app_db)) as log,
    ):
        newest, waiting = store.newest_lessons(), store.open_proposals()
        approved = () if newest is None else newest.lessons
        draft = make_review(
            log.rated_entries(Track.MAIN),
            log.outcomes(),
            backtest,
            store.weights_versions(),
            approved,
            0 if newest is None else newest.version,
            waiting,
            settings,
            MarketCalendar(settings.market),
            moment,
        )
        summary = draft.review.summary
        still_open = [
            stored.content
            for stored in waiting
            if stored.id not in draft.outdated and isinstance(stored.content, LessonProposal)
        ]
        in_use = [entry.lesson for entry in approved]
        lessons, text = _lessons(summary, in_use, still_open, store, settings, explain, moment)
        review = store.add_review(
            replace(draft.review, lessons_text=text),
            [*draft.proposals, *lessons],
            draft.outdated,
            settings.learning,
        )
    logger.info(
        "Review %d: proposals for weights %d, for lessons %d",
        review.id,
        len(draft.proposals),
        len(lessons),
    )
    return review


def _lessons(
    summary: LearningSummary,
    in_use: Sequence[LessonProposal],
    waiting: Sequence[LessonProposal],
    store: LearningStore,
    settings: Settings,
    explain: ModelFactory | None,
    moment: datetime,
) -> tuple[Sequence[LessonProposal], str]:
    """Return the new lessons, and where they come from or why there are none."""
    if explain is None:
        return (), LESSONS_NOT_WANTED_TEXT
    try:
        model = explain(settings)
    except ApiKeyError as error:
        return (), lessons_no_key_text(str(error))
    if model is None:
        return (), LESSONS_OFF_TEXT
    if model.provider == SAMPLE_PROVIDER:
        return sample_lessons(summary), SAMPLE_LESSONS_TEXT
    rules = settings.learning
    if summary.cases < rules.min_cases:
        return (), too_few_outlooks_text(summary.cases, rules.min_cases)
    spent = store.cost_of_day(moment.astimezone(UTC).date())
    if reaches_limit(spent, rules.max_cost_per_day_usd, model.prices):
        return (), lessons_cap_text(spent, rules.max_cost_per_day_usd)
    return _ask(summary, in_use, waiting, store, settings, model, moment)


def _ask(
    summary: LearningSummary,
    in_use: Sequence[LessonProposal],
    waiting: Sequence[LessonProposal],
    store: LearningStore,
    settings: Settings,
    model: SelectedModel,
    moment: datetime,
) -> tuple[Sequence[LessonProposal], str]:
    """Ask a model for lessons and store the request with its cost."""
    document = lesson_document(summary, in_use, waiting)
    reply = ask_model(
        model,
        ExplanationRequest(lesson_prompt(settings), document, lessons_schema(), model.model),
        lambda answer: checked_lessons(answer, summary, settings.learning),
        settings.explain.attempts,
        _LOG_NAME,
    )
    cost = usage_cost(reply.usage, model.prices)
    store.add_answer(
        LessonAnswerRecord(
            created_at=moment,
            provider=model.provider,
            model=model.model,
            effort=model.effort,
            answered_by=reply.answered_by,
            prompt_version=LESSON_PROMPT_VERSION,
            input_document=document,
            answer=reply.content,
            failure=None if reply.error is None else str(reply.error),
            attempts=reply.attempts,
            usage=reply.usage,
            cost_usd=cost,
        )
    )
    if reply.content is None:
        logger.error("No lessons, %s", reply.error)
        return (), lessons_failed_text(str(reply.error))
    return reply.content, lessons_proposed_text(len(reply.content), cost)
