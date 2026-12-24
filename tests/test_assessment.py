"""Which written text about a stock counts for a scan, from the stores up."""

import dataclasses
from collections.abc import Iterator
from contextlib import closing
from datetime import date, datetime, timedelta

import pytest

from stock_scanner.assessment import (
    Assessment,
    assessment_summaries,
    can_be_written,
    newest_assessment,
)
from stock_scanner.check.run import stored_check
from stock_scanner.config import Settings
from stock_scanner.explain.selection import SAMPLE_PROVIDER
from stock_scanner.history.entry import LogSource
from stock_scanner.storage.check_store import CheckRecord, CheckStore
from stock_scanner.storage.explanation_store import ExplanationRecord, ExplanationStore
from tests.check_helpers import FRIDAY_EVENING, CheckWorld
from tests.helpers import FRIDAY, tune

HOUR = timedelta(hours=1)
MONDAY = date(2024, 6, 17)
THURSDAY = date(2024, 6, 13)
RUN, CHECK = LogSource.DAILY_RUN, LogSource.CHECK_ON_DEMAND


class Texts:
    """The stores, and the records of AAA that a test puts into them.

    The scan of the small market left sample explanations of AAA, BBB and CCC.
    """

    def __init__(self, world: CheckWorld) -> None:
        path = world.settings.storage.app_db
        world.check()
        with closing(CheckStore(path)) as checks:
            check = checks.newest_check("AAA")
        assert check is not None
        self.check: CheckRecord = check
        self.explanations = ExplanationStore(path)
        self.checks = CheckStore(path)
        explanation = self.explanations.newest_explanation("AAA", FRIDAY)
        assert explanation is not None
        self.explanation: ExplanationRecord = explanation

    def explain(self, ticker: str, moment: datetime, *, failed: bool = False) -> None:
        record = self.explanation
        changes = {"explanation": None, "failure": "declined"} if failed else {}
        key = dataclasses.replace(record.key, ticker=ticker)
        self.explanations.add(dataclasses.replace(record, key=key, created_at=moment, **changes))

    def add_check(
        self,
        ticker: str,
        moment: datetime,
        *,
        as_of: date = FRIDAY,
        failed: bool = False,
        provider: str = "anthropic",
    ) -> None:
        record = self.check
        assert record.key is not None
        changes = {"answer": None, "failure": "refused"} if failed else {}
        self.checks.add(
            dataclasses.replace(
                record,
                check=record.check.model_copy(update={"ticker": ticker, "as_of": as_of}),
                key=dataclasses.replace(
                    record.key, ticker=ticker, scan_date=as_of, provider=provider
                ),
                created_at=moment,
                **changes,
            )
        )

    def newest(self, ticker: str) -> Assessment | None:
        """Return the choice, after comparing it with what the list says."""
        chosen = newest_assessment(ticker, FRIDAY, self.explanations, self.checks)
        summary = assessment_summaries(FRIDAY, self.explanations, self.checks).get(ticker)
        if chosen is None:
            assert summary is None
            return None
        assert summary is not None
        assert (summary.provider, summary.created_at) == (chosen.provider, chosen.created_at)
        assert (summary.state == "written") == (chosen.explanation is not None)
        if chosen.explanation is not None:
            assert summary.points == chosen.explanation.news_adjustment.points
        return chosen


@pytest.fixture
def texts(world: CheckWorld) -> Iterator[Texts]:
    opened = Texts(world)
    yield opened
    opened.explanations.close()
    opened.checks.close()


def test_nothing(texts: Texts) -> None:
    assert texts.newest("NEW") is None


def test_only_a_daily_explanation(texts: Texts) -> None:
    texts.explain("NEW", FRIDAY_EVENING)
    chosen = texts.newest("NEW")
    assert chosen is not None
    assert (chosen.source, chosen.as_of, chosen.created_at) == (RUN, FRIDAY, FRIDAY_EVENING)
    assert (chosen.explanation, chosen.failure) == (texts.explanation.explanation, None)


def test_only_a_check(texts: Texts) -> None:
    texts.add_check("NEW", FRIDAY_EVENING, as_of=MONDAY)
    chosen = texts.newest("NEW")
    assert chosen is not None
    assert (chosen.source, chosen.as_of) == (CHECK, MONDAY)
    assert texts.check.answer is not None
    assert chosen.explanation == texts.check.answer.explanation
    assert (chosen.model, chosen.answered_by) == ("fake-1", "fake-1-dated")


@pytest.mark.parametrize(("check_after", "expected"), [(HOUR, CHECK), (-HOUR, RUN)])
def test_the_text_written_last_counts(
    texts: Texts, check_after: timedelta, expected: LogSource
) -> None:
    texts.explain("NEW", FRIDAY_EVENING)
    texts.add_check("NEW", FRIDAY_EVENING + check_after)
    chosen = texts.newest("NEW")
    assert chosen is not None
    assert chosen.source == expected


def test_a_check_of_an_earlier_date_does_not_count(texts: Texts) -> None:
    texts.add_check("NEW", FRIDAY_EVENING + HOUR, as_of=THURSDAY)
    assert texts.newest("NEW") is None
    texts.explain("NEW", FRIDAY_EVENING)
    chosen = texts.newest("NEW")
    assert chosen is not None
    assert chosen.source == RUN


@pytest.mark.parametrize("failed_check", [True, False])
def test_a_written_text_counts_more_than_a_later_failure(texts: Texts, failed_check: bool) -> None:
    texts.explain("NEW", FRIDAY_EVENING + (not failed_check) * HOUR, failed=not failed_check)
    texts.add_check("NEW", FRIDAY_EVENING + failed_check * HOUR, failed=failed_check)
    chosen = texts.newest("NEW")
    assert chosen is not None
    assert chosen.source == (RUN if failed_check else CHECK)
    assert chosen.explanation is not None
    # The same within one source.
    texts.add_check("CCD", FRIDAY_EVENING)
    texts.add_check("CCD", FRIDAY_EVENING + HOUR, failed=True)
    within = texts.newest("CCD")
    assert within is not None
    assert within.created_at == FRIDAY_EVENING


def test_the_newest_of_two_failures(texts: Texts) -> None:
    texts.explain("NEW", FRIDAY_EVENING, failed=True)
    texts.add_check("NEW", FRIDAY_EVENING + HOUR, failed=True)
    chosen = texts.newest("NEW")
    assert chosen is not None
    assert (chosen.source, chosen.explanation, chosen.failure) == (CHECK, None, "refused")


def test_a_newer_sample_goes_before_an_older_text_of_a_model(texts: Texts) -> None:
    texts.add_check("NEW", FRIDAY_EVENING)
    texts.add_check("NEW", FRIDAY_EVENING + HOUR, provider=SAMPLE_PROVIDER)
    chosen = texts.newest("NEW")
    assert chosen is not None
    assert chosen.provider == SAMPLE_PROVIDER


def test_a_check_without_a_rating_is_no_assessment(world: CheckWorld, texts: Texts) -> None:
    world.check("DDD")
    assert stored_check("DDD", world.settings) is not None
    assert texts.newest("DDD") is None


def test_what_can_be_written(settings: Settings) -> None:
    assert can_be_written(settings, is_rated=True)
    assert not can_be_written(settings, is_rated=False)
    assert not can_be_written(tune(settings, "explain", provider="off"), is_rated=True)
