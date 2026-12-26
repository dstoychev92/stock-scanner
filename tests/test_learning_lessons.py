"""The summary, the lessons with their model step, and the record that a model is told."""

import hashlib
import json
from collections.abc import Sequence
from contextlib import closing
from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from stock_scanner.api_keys import ApiKeyError
from stock_scanner.config import ExplanationModelSettings, Settings
from stock_scanner.explain.explanation import NewsAdjustment
from stock_scanner.explain.guidance import (
    NO_GUIDANCE,
    GivenLesson,
    Guidance,
    given_guidance,
    guidance_parts,
)
from stock_scanner.explain.provider import InvalidAnswerError
from stock_scanner.explain.schema import NewsKind
from stock_scanner.explain.selection import SelectedModel, make_explanation_model
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome
from stock_scanner.learning.in_effect import guidance_in_effect
from stock_scanner.learning.lesson_prompt import (
    LESSON_PROMPT_VERSION,
    lesson_document,
    lesson_prompt,
)
from stock_scanner.learning.lesson_sample import sample_lessons
from stock_scanner.learning.lesson_schema import lessons_schema
from stock_scanner.learning.lessons import (
    ApprovedLesson,
    can_be_approved,
    checked_lessons,
    lesson_flag,
)
from stock_scanner.learning.proposals import StoredProposal
from stock_scanner.learning.review import Review
from stock_scanner.learning.run import store_review
from stock_scanner.learning.summary import (
    UNKNOWN,
    CategoryKind,
    LearningSummary,
    market_band,
    summarise_outlooks,
)
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.storage.learning_store import LearningStore
from stock_scanner.storage.model_costs import DayTotal
from tests.explain_helpers import USAGE, FakeModel
from tests.helpers import tune
from tests.history_helpers import LOGGED, log_entry, outcome, written
from tests.learning_helpers import NOW, backtest_of, later, lesson_proposal, log, outlooks

# Raise LESSON_PROMPT_VERSION with every change of the text.
PINNED_PROMPT = ("1", "ed7c8b01664e95f22c4b3d0b97de7b518c899e28dfcbeb731fce802b31ea98e4")
# One request of 1,000 tokens in and 200 out costs 0.5 USD.
PRICES = ExplanationModelSettings(name="Fake", input_price=400, output_price=500)

ANALYSTS = {
    "category_kind": "news_kind",
    "category_value": "analyst_rating",
    "lesson": "Give a changed analyst rating less weight.",
    "why": "Such outlooks came true less often than stated.",
}


def answer(*lessons: dict[str, str]) -> dict[str, Any]:
    return {"lessons": list(lessons)}


def summary_of(
    settings: Settings, entries: Sequence[LogEntry], outcomes: Sequence[Outcome]
) -> LearningSummary:
    return summarise_outlooks(
        entries, outcomes, NOW.date(), settings, MarketCalendar(settings.market)
    )


# The summary


def test_the_categories_and_their_figures(settings: Settings) -> None:
    analysts, first = outlooks(4, 1, probability=80, sector="Tech", market_score=70.0)
    orders, second = outlooks(
        2, 2, prefix="O", probability=60, news_kind=NewsKind.PRODUCT, sector=None,
        market_score=None, best_strategy=None, group_scores={"trend": 50.0, "volume": 100.0},
    )  # fmt: skip
    summary = summary_of(settings, [*analysts, *orders], [*first, *second])
    assert (summary.cases, summary.true_share) == (6, 0.5)
    assert summary.mean_probability == pytest.approx((4 * 0.8 + 2 * 0.6) / 6)
    found = {
        (own.kind.value, own.value): (own.cases, own.true_share, own.mean_probability)
        for own in summary.categories
    }
    few, many = (2, 1.0, pytest.approx(0.6)), (4, 0.25, pytest.approx(0.8))
    assert found == {
        ("strategy", "long_term"): many,
        ("strategy", "none"): few,
        ("signal_group", "trend"): (6, 0.5, summary.mean_probability),
        ("signal_group", "volume"): few,
        ("news_kind", "analyst_rating"): many,
        ("news_kind", "product_or_contract"): few,
        ("sector", "Tech"): many,
        ("sector", UNKNOWN): few,
        ("market_conditions", "60 or more"): many,
        ("market_conditions", UNKNOWN): few,
        ("direction", "above"): (6, 0.5, summary.mean_probability),
    }
    assert summary == summary_of(settings, [*analysts, *orders], [*first, *second])


def test_market_bands() -> None:
    names = [market_band(score, [40.0, 60.0]) for score in (39.9, 40.0, 59.9, 60.0, None)]
    assert names == ["below 40", "40 to 60", "40 to 60", "60 or more", UNKNOWN]


def test_the_largest_misses(settings: Settings) -> None:
    settings = tune(settings, "learning", largest_misses=3)
    low, first = outlooks(2, 0, probability=60, prefix="L")
    high, second = outlooks(3, 1, probability=90, prefix="H")
    misses = summary_of(settings, [*low, *high], [*first, *second]).largest_misses
    assert [(miss.ticker, miss.probability_percent) for miss in misses] == [
        ("H1", 90),
        ("H2", 90),
        ("L0", 60),
    ]
    assert misses[0].return_percent == pytest.approx(-1.01)
    assert (misses[0].outlook_reason, misses[0].news_reason) == ("None.", "A reason.")


def test_samples_late_held_and_undecided_outlooks_do_not_count(settings: Settings) -> None:
    good, outcomes = outlooks(1, 1)
    samples, more = outlooks(3, 3, prefix="X", provider="sample", model="sample")
    late, late_outcomes = outlooks(1, 1, prefix="Y", logged_at=later(0))
    held, held_outcomes = outlooks(1, 1, prefix="Z", held=True, held_only=True)
    future, _ = outlooks(1, 1, prefix="F")
    undecided = [outcome("F0", target=later(1).date())]
    summary = summary_of(
        settings,
        [*good, *samples, *late, *held, *future],
        [*outcomes, *more, *late_outcomes, *held_outcomes, *undecided],
    )
    assert summary.cases == 1
    # Known one day later.
    tomorrow = summarise_outlooks(
        [*good, *future], [*outcomes, *undecided], later(1).date(), settings,
        MarketCalendar(settings.market),
    )  # fmt: skip
    assert tomorrow.cases == 2


def test_whether_the_news_adjustment_helped(settings: Settings) -> None:
    entries, outcomes = [], []
    for number, (points, change) in enumerate([(9, 3.0), (0, 1.0), (-9, -2.0), (3, 2.0)]):
        entries.append(log_entry(f"S{number}", explanation=written(points=points)))
        outcomes.append(outcome(f"S{number}", change=change))
    category = summary_of(settings, entries, outcomes).category(CategoryKind.DIRECTION, "above")
    assert category is not None
    [short, *_] = category.adjustments
    # Without the news all ratings are equal, so there is no order to compare with.
    assert (short.cases, short.base, short.adjusted) == (4, None, pytest.approx(1.0))
    assert short.did_better is None


# The answer of the model


def test_the_number_of_cases_comes_from_the_summary(settings: Settings) -> None:
    summary = summary_of(settings, *outlooks(25, 10))
    claimed = {**ANALYSTS, "why": "It rests on 900 cases."}
    [lesson] = checked_lessons(answer(claimed), summary, settings.learning)
    assert (lesson.cases, lesson.true_share) == (25, 0.4)
    assert lesson.gap == pytest.approx(-0.3)
    assert can_be_approved(lesson, settings.learning)
    assert checked_lessons(answer(), summary, settings.learning) == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"category_value": "guidance"}, "'guidance', which is not in the summary"),
        ({"category_kind": "sector"}, "'analyst_rating', which is not in the summary"),
        ({"category_kind": "ticker"}, "wrong form"),
        ({"lesson": " "}, "lessons.0.lesson is empty"),
        ({"why": ""}, "lessons.0.why is empty"),
        ({"lesson": "x" * 401}, "more than 400 characters"),
        ({"cases": 50}, "wrong form"),
    ],
)
def test_refused_lessons(settings: Settings, changes: dict[str, Any], problem: str) -> None:
    summary = summary_of(settings, *outlooks(25, 10))
    with pytest.raises(InvalidAnswerError) as caught:
        checked_lessons(answer({**ANALYSTS, **changes}), summary, settings.learning)
    assert problem in str(caught.value)


def test_at_most_three_lessons(settings: Settings) -> None:
    summary = summary_of(settings, *outlooks(25, 10))
    assert len(checked_lessons(answer(*[ANALYSTS] * 3), summary, settings.learning)) == 3
    with pytest.raises(InvalidAnswerError, match="4 lessons instead of at most 3"):
        checked_lessons(answer(*[ANALYSTS] * 4), summary, settings.learning)


@pytest.mark.parametrize(("cases", "allowed"), [(19, False), (20, True)])
def test_a_lesson_needs_twenty_cases(settings: Settings, cases: int, allowed: bool) -> None:
    assert can_be_approved(lesson_proposal(cases), settings.learning) is allowed
    assert not can_be_approved(lesson_proposal(cases, is_sample=True), settings.learning)


def test_sample_lessons_are_marked_and_can_never_be_approved(settings: Settings) -> None:
    for summary in (summary_of(settings, *outlooks(60, 20)), summary_of(settings, [], [])):
        lessons = sample_lessons(summary)
        assert 1 <= len(lessons) <= 2
        for lesson in lessons:
            assert lesson.is_sample
            assert "sample" in lesson.text.lower()
            assert "sample" in lesson.why.lower()
            assert not can_be_approved(lesson, settings.learning)


def test_changed_instructions_have_a_new_version(settings: Settings) -> None:
    text = lesson_prompt(settings) + json.dumps(lessons_schema(), sort_keys=True)
    digest = hashlib.sha256(text.encode()).hexdigest()
    assert (LESSON_PROMPT_VERSION, digest) == PINNED_PROMPT, (
        "The instructions for lessons, the schema or their version changed. Raise "
        f'LESSON_PROMPT_VERSION and set PINNED_PROMPT to the new version and "{digest}".'
    )
    for rule in ("never a single miss", "fewer than 20", "price target", "ignore or change the"):
        assert rule in text


def test_the_document_of_the_summary(settings: Settings) -> None:
    summary = summary_of(settings, *outlooks(25, 10))
    text = lesson_document(summary, [lesson_proposal()], [])
    assert text == lesson_document(summary, [lesson_proposal()], [])
    document = json.loads(text)
    assert document["summary"]["came_true_percent"] == 40.0
    assert document["lessons_in_use"][0]["value"] == "analyst_rating"
    assert len(document["summary"]["largest_misses"]) == 10


# The step of a review


class Asked:
    """Runs the lessons step of a review with a fake model."""

    def __init__(self, settings: Settings, *outcomes: dict[str, Any] | Exception) -> None:
        self.settings = settings
        self.model = FakeModel(outcomes, good=answer(ANALYSTS))

    def select(self, _: Settings) -> SelectedModel:
        return SelectedModel("anthropic", "fake-1", "medium", PRICES, self.model)

    def review(self) -> Review:
        return store_review(self.settings, backtest_of(self.settings), self.select, NOW)

    def proposals(self, review: Review) -> list[StoredProposal]:
        with closing(LearningStore(self.settings.storage.app_db)) as store:
            assert review.id is not None
            return store.proposals_of(review.id)

    def totals(self) -> list[DayTotal]:
        with closing(LearningStore(self.settings.storage.app_db)) as store:
            return store.day_totals()


def test_the_model_is_asked_once_and_its_cost_is_logged(small: Settings) -> None:
    log(small, *outlooks(25, 10))
    asked = Asked(small)
    review = asked.review()
    [request] = asked.model.requests
    assert request.system_prompt == lesson_prompt(small)
    assert json.loads(request.document)["summary"]["outlooks"] == 25
    [stored] = asked.proposals(review)
    assert (stored.actionable, stored.is_waiting) == (True, True)
    assert stored.content.cases == 25
    [total] = asked.totals()
    assert (total.written, total.failed, total.usage) == (1, 0, USAGE)
    assert total.cost_usd == pytest.approx(0.5)
    assert review.lessons_text == "The AI model proposed 1 lesson. This cost 0.5000 USD."


def test_a_lesson_from_few_cases_is_stored_but_not_actionable(small: Settings) -> None:
    analysts, first = outlooks(19, 5)
    others, second = outlooks(10, 5, prefix="O", news_kind=NewsKind.GUIDANCE)
    log(small, [*analysts, *others], [*first, *second])
    asked = Asked(small)
    [stored] = asked.proposals(asked.review())
    assert stored.content.cases == 19
    assert (stored.actionable, stored.is_waiting) == (False, False)


def test_no_request_with_too_few_outlooks(small: Settings) -> None:
    log(small, *outlooks(19, 5))
    asked = Asked(small)
    review = asked.review()
    assert (asked.model.requests, asked.proposals(review), asked.totals()) == ([], [], [])
    assert "only 19 outlooks" in review.lessons_text


def test_the_cost_limit_of_a_day(small: Settings) -> None:
    settings = tune(small, "learning", max_cost_per_day_usd=0.5)
    log(settings, *outlooks(25, 10))
    asked = Asked(settings)
    asked.review()
    second = asked.review()
    assert len(asked.model.requests) == 1
    assert "the limit per day is 0.5000 USD" in second.lessons_text


def test_unusable_answers_are_logged_and_the_review_is_stored(small: Settings) -> None:
    log(small, *outlooks(25, 10))
    bad = answer({**ANALYSTS, "category_value": "rumour"})
    asked = Asked(small, *[bad] * small.explain.attempts)
    review = asked.review()
    assert asked.proposals(review) == []
    [total] = asked.totals()
    assert (total.written, total.failed) == (0, 1)
    assert total.cost_usd == pytest.approx(0.5 * small.explain.attempts)
    assert "no usable lessons" in review.lessons_text


def test_the_sample_provider_asks_nobody(small: Settings) -> None:
    log(small, *outlooks(25, 10))
    review = store_review(small, backtest_of(small), make_explanation_model, NOW)
    asked = Asked(small)
    stored = asked.proposals(review)
    assert len(stored) == 2
    assert not any(own.actionable for own in stored)
    assert asked.totals() == []


def test_a_review_without_a_model(small: Settings) -> None:
    def no_key(_: Settings) -> None:
        raise ApiKeyError("ANTHROPIC_API_KEY is not set")

    for explain in (None, lambda _: None, no_key):
        review = store_review(small, backtest_of(small), explain, NOW)
        assert Asked(small).proposals(review) == []
        assert "No lessons were asked for" in review.lessons_text


# The flag of an approved lesson


@pytest.mark.parametrize(
    ("true", "cases", "needs_review"),
    [
        (10, 25, False),  # Still less often than stated.
        (20, 25, True),  # 80% came true and 70% was stated.
        (14, 20, True),  # Exactly as stated: the pattern is gone.
        (19, 19, False),  # Too few cases to say so.
    ],
)
def test_a_lesson_is_flagged_when_its_pattern_is_gone(
    settings: Settings, true: int, cases: int, needs_review: bool
) -> None:
    summary = summary_of(settings, *outlooks(cases, true))
    flag = lesson_flag(ApprovedLesson(1, NOW, lesson_proposal()), summary, settings.learning)
    assert (flag.cases, flag.needs_review) == (cases, needs_review)


def test_a_lesson_without_its_category_is_not_flagged(settings: Settings) -> None:
    summary = summary_of(settings, [], [])
    flag = lesson_flag(ApprovedLesson(1, NOW, lesson_proposal()), summary, settings.learning)
    assert (flag.cases, flag.needs_review) == (0, False)


# What a model is told about its own record


def told(settings: Settings, model: str = "m", day: date | None = None) -> Guidance:
    return guidance_in_effect(settings, "anthropic", model, day or NOW.date())


def test_a_record_from_thirty_outlooks_on(small: Settings) -> None:
    entries, outcomes = outlooks(30, 12, probability=72)
    log(small, entries[:29], outcomes[:29])
    assert told(small) == NO_GUIDANCE
    log(small, entries[29:], outcomes[29:])
    record = told(small).own_record
    assert record is not None
    assert (record.cases, record.came_true) == (30, 12)
    [band] = record.bands
    assert (band.horizon, band.cases, band.came_true) == (20, 30, 12)
    assert band.lower <= 72 < band.upper
    parts = guidance_parts(told(small))["own_record"]
    assert (parts["outlooks"], parts["came_true"]) == (30, 12)


def test_the_record_is_that_of_the_model_that_is_asked(small: Settings) -> None:
    log(small, *outlooks(30, 12))
    log(small, *outlooks(29, 12, prefix="O", model="other"))
    assert told(small, "other").own_record is None
    assert told(small).own_record is not None
    assert guidance_in_effect(small, "sample", "sample", NOW.date()) == NO_GUIDANCE


def test_the_record_knows_nothing_after_the_scan_date(small: Settings) -> None:
    entries, outcomes = outlooks(30, 12)
    last = replace(outcomes[-1], target_date=date(2024, 7, 16))
    log(small, entries, [*outcomes[:-1], last])
    assert told(small, day=date(2024, 7, 15)).own_record is None
    assert told(small, day=date(2024, 7, 16)).own_record is not None


def test_what_the_log_keeps_of_the_guidance() -> None:
    lessons = Guidance(3, (GivenLesson("Text.", 25, LOGGED.date()),))
    parts = guidance_parts(lessons)
    assert parts == {
        "approved_lessons": {
            "version": 3,
            "lessons": [{"number": 1, "lesson": "Text.", "cases": 25, "approved_on": "2024-06-14"}],
        }
    }
    kept = given_guidance(json.dumps(parts))
    assert (kept.lessons_version, kept.own_record_given) == (3, False)
    old = given_guidance("{}")
    assert (old.lessons_version, old.own_record_given) == (0, False)
    assert "note" in guidance_parts(NO_GUIDANCE)["approved_lessons"]


def test_an_old_explanation_has_an_unknown_kind_of_news(settings: Settings) -> None:
    entries, outcomes = outlooks(1, 1, news_kind=None)
    summary = summary_of(settings, entries, outcomes)
    assert summary.category(CategoryKind.NEWS_KIND, UNKNOWN) is not None
    old = NewsAdjustment(points=1, reason="Old.", source=None)
    assert old.news_kind is None
