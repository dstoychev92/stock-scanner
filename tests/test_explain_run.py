"""A run of the explanation step with fake models."""

from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from stock_scanner.api_keys import ApiKeyError
from stock_scanner.backtest.result import BacktestResult
from stock_scanner.config import ExplanationModelSettings, Settings
from stock_scanner.explain.provider import (
    BadRequestError,
    InvalidAnswerError,
    ModelKeyError,
    ModelRefusalError,
    ModelUnavailableError,
)
from stock_scanner.explain.report import ExplainReport, StopReason
from stock_scanner.explain.run import explain_stocks
from stock_scanner.explain.sample import SampleModel
from stock_scanner.explain.selection import SelectedModel, make_explanation_model
from stock_scanner.explain.texts import NOT_RATED_TEXT
from stock_scanner.scan import ScanResult
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import ExplanationStore
from tests.company_helpers import NOW, news_item
from tests.explain_helpers import USAGE, FakeModel, answer_with
from tests.helpers import tune

# One request of 1,000 tokens in and 200 out costs 0.5 USD.
PRICES = ExplanationModelSettings(name="Fake", input_price=400, output_price=500)
ALL = ["AAA", "BBB", "CCC"]
BAD = answer_with("why_now", "")
DAY = NOW.date()


@dataclass
class Bench:
    """Everything a run needs, with stores in a temporary folder."""

    scan: ScanResult
    backtest: BacktestResult
    settings: Settings
    store: ExplanationStore
    companies: CompanyStore
    progress: list[tuple[int, int]] = field(default_factory=list)
    now: datetime = NOW

    def run(self, writer: FakeModel, tickers: list[str] = ALL, **selected: object) -> ExplainReport:
        choice = SelectedModel("anthropic", "fake-1", "medium", PRICES, writer)
        return explain_stocks(
            tickers,
            self.scan,
            self.backtest,
            replace(choice, **selected),
            self.store,
            self.companies,
            self.settings,
            now=lambda: self.now,
            on_progress=lambda done, total: self.progress.append((done, total)),
        )


@pytest.fixture
def bench(
    small_scan: tuple[ScanResult, BacktestResult], settings: Settings, tmp_path: Path
) -> Iterator[Bench]:
    path = tmp_path / "app.sqlite"
    with closing(ExplanationStore(path)) as store, closing(CompanyStore(path)) as companies:
        for number, ticker in enumerate(ALL, start=1):
            companies.add_news(ticker, [news_item(number)], NOW)
        yield Bench(*small_scan, settings, store, companies)


def test_every_stock_is_written_and_stored(bench: Bench) -> None:
    model = FakeModel()
    report = bench.run(model, ["BBB", "AAA", "BBB"])
    assert (report.tickers, report.written) == (["BBB", "AAA"], ["BBB", "AAA"])
    assert (report.usage, report.cost_usd) == (USAGE + USAGE, pytest.approx(1.0))
    assert report.stop_reason is None
    assert bench.progress == [(1, 2), (2, 2)]
    record = bench.store.newest_explanation("AAA", bench.scan.scan_date)
    assert record is not None
    assert record.explanation is not None
    assert (record.key.model, record.answered_by) == ("fake-1", "fake-1-dated")
    assert record.input_document == model.requests[1].document
    assert record.cost_usd == pytest.approx(0.5)
    assert record.explanation.news.claims[0].sources[0].link == "https://news/1"
    assert model.requests[0].model == "fake-1"


def test_a_stored_explanation_is_used_again(bench: Bench) -> None:
    bench.settings = tune(bench.settings, "explain", max_cost_per_day_usd=100.0)
    bench.run(FakeModel())
    again = FakeModel()
    report = bench.run(again)
    assert again.requests == []
    assert (report.written, report.reused, report.cost_usd) == ([], ALL, 0)
    bench.companies.add_news("BBB", [news_item(9)], NOW)
    report = bench.run(again)
    assert (report.written, report.reused) == (["BBB"], ["AAA", "CCC"])
    assert bench.run(again, model="fake-2").written == ALL
    assert bench.run(again, effort="high").written == ALL
    assert bench.run(again, effort="high").reused == ALL
    record = bench.store.newest_explanation("AAA", bench.scan.scan_date)
    assert record is not None
    assert record.key.effort == "high"


def test_reuse_is_possible_after_the_limit(bench: Bench) -> None:
    bench.settings = tune(bench.settings, "explain", max_cost_per_day_usd=1.0)
    bench.run(FakeModel(), ["AAA", "BBB"])
    report = bench.run(FakeModel(), ["AAA", "BBB"])
    assert (report.reused, report.stop_reason) == (["AAA", "BBB"], None)


def test_the_cost_limit_stops_the_requests_of_a_day(bench: Bench) -> None:
    bench.settings = tune(bench.settings, "explain", max_cost_per_day_usd=0.9)
    model = FakeModel()
    report = bench.run(model)
    assert len(model.requests) == 2
    assert (report.written, report.not_attempted) == (["AAA", "BBB"], ["CCC"])
    assert report.stop_reason == StopReason.COST_CAP
    assert "1.0000 USD" in (report.stop_detail or "")
    assert bench.run(model).not_attempted == ["CCC"]
    bench.now = NOW + timedelta(days=1)
    assert bench.run(model).written == ["CCC"]


def test_failed_answers_count_toward_the_limit(bench: Bench) -> None:
    bench.settings = tune(bench.settings, "explain", max_cost_per_day_usd=0.9)
    refusal = ModelRefusalError("no", USAGE, "fake-1-dated")
    report = bench.run(FakeModel([refusal, refusal]))
    assert report.not_attempted == ["CCC"]
    assert bench.store.cost_of_day(DAY) == pytest.approx(1.0)


def test_a_model_without_prices_has_no_limit(bench: Bench) -> None:
    bench.run(FakeModel())
    bench.settings = tune(bench.settings, "explain", max_cost_per_day_usd=0.1)
    report = bench.run(FakeModel(), provider="sample", prices=None)
    assert report.written == ALL


def test_one_failure_does_not_stop_the_others(bench: Bench) -> None:
    report = bench.run(FakeModel([ModelRefusalError("declined", USAGE, "m")]))
    assert report.failed == {"AAA": "declined"}
    assert report.written == ["BBB", "CCC"]
    record = bench.store.newest_record("AAA", bench.scan.scan_date)
    assert record is not None
    assert (record.failure, record.explanation, record.attempts) == ("declined", None, 1)
    assert (record.usage, record.answered_by) == (USAGE, "m")


def test_an_invalid_answer_is_asked_for_again(bench: Bench) -> None:
    model = FakeModel([BAD])
    report = bench.run(model, ["AAA"])
    assert (report.written, report.usage) == (["AAA"], USAGE + USAGE)
    record = bench.store.newest_record("AAA", bench.scan.scan_date)
    assert record is not None
    assert (record.attempts, record.usage, record.failure) == (2, USAGE + USAGE, None)


def test_attempts_are_limited(bench: Bench) -> None:
    model = FakeModel([BAD, BAD])
    report = bench.run(model, ["AAA", "BBB"])
    assert report.failed == {"AAA": "why_now is empty"}
    assert report.written == ["BBB"]
    assert len(model.requests) == 3
    record = bench.store.newest_record("AAA", bench.scan.scan_date)
    assert record is not None
    assert (record.attempts, record.usage) == (2, USAGE + USAGE)


def test_an_answer_that_cannot_improve_is_not_repeated(bench: Bench) -> None:
    model = FakeModel([InvalidAnswerError("cut off", USAGE, "m", may_retry=False)])
    assert bench.run(model, ["AAA"]).failed == {"AAA": "cut off"}
    assert len(model.requests) == 1


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (ModelKeyError("bad key"), StopReason.KEY),
        (BadRequestError("bad request"), StopReason.BAD_REQUEST),
    ],
)
def test_errors_that_no_request_survives(
    bench: Bench, error: Exception, reason: StopReason
) -> None:
    model = FakeModel([error])
    report = bench.run(model)
    assert len(model.requests) == 1
    assert (report.stop_reason, report.stop_detail) == (reason, str(error))
    assert report.failed == {"AAA": str(error)}
    assert report.not_attempted == ["BBB", "CCC"]


def test_an_unavailable_model_stops_the_run_after_some_failures(bench: Bench) -> None:
    bench.settings = tune(bench.settings, "explain", max_consecutive_failures=2)
    down = ModelUnavailableError("down")
    report = bench.run(FakeModel([down, down]))
    assert (report.stop_reason, report.not_attempted) == (StopReason.UNAVAILABLE, ["CCC"])
    report = bench.run(FakeModel([down, BAD, BAD, down]))
    assert report.stop_reason is None
    assert list(report.failed) == ALL


def test_a_stock_outside_the_scan(bench: Bench) -> None:
    report = bench.run(FakeModel(), ["DDD", "AAA"])
    assert report.failed == {"DDD": NOT_RATED_TEXT}
    assert report.written == ["AAA"]
    assert bench.store.newest_record("DDD", bench.scan.scan_date) is None


def test_the_day_of_the_limit_is_utc(bench: Bench) -> None:
    bench.settings = tune(bench.settings, "explain", max_cost_per_day_usd=0.5)
    bench.now = datetime(2026, 12, 23, 23, 59, tzinfo=UTC)
    assert bench.run(FakeModel(), ["AAA"]).written == ["AAA"]
    bench.now += timedelta(minutes=2)
    assert bench.run(FakeModel(), ["BBB"]).written == ["BBB"]


def test_the_settings_choose_the_model(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    def choose(name: str) -> SelectedModel | None:
        return make_explanation_model(tune(settings, "explain", provider=name))

    default = make_explanation_model(settings)
    assert default is not None
    assert isinstance(default.writer, SampleModel)
    assert (default.provider, default.model, default.prices) == ("sample", "sample", None)
    assert default.effort == "none"
    assert choose("off") is None
    with pytest.raises(ApiKeyError, match="ANTHROPIC_API_KEY is not set"):
        choose("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-key")
    real = choose("anthropic")
    assert real is not None
    assert real.effort == settings.explain.effort
    thorough = make_explanation_model(
        tune(settings, "explain", provider="anthropic", effort="high")
    )
    assert thorough is not None
    assert thorough.effort == "high"
    assert (real.provider, real.model) == ("anthropic", settings.explain.model)
    assert real.prices == settings.explain.models[settings.explain.model]
