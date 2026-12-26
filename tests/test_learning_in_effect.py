"""Approved weights and lessons in everything that rates, writes or logs."""

import json
import sys
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stock_scanner import cli
from stock_scanner.api.app import create_app
from stock_scanner.backtest.result import BacktestResult
from stock_scanner.config import Settings, StrategySettings
from stock_scanner.explain.selection import make_explanation_model
from stock_scanner.learning.decide import approve, remove_lesson, undo_weight
from stock_scanner.learning.in_effect import settings_in_effect
from stock_scanner.pipeline import (
    PipelineResult,
    backtest_cached_prices,
    fit_chance,
    review_results,
    run_pipeline,
)
from stock_scanner.plans.on_demand import newest_plan_tests
from stock_scanner.scan import ScanResult
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.strategies import Strategy
from tests.chance_helpers import brief
from tests.check_helpers import FRIDAY_EVENING, CheckWorld
from tests.helpers import FRIDAY, FakeProvider, scan_bars
from tests.learning_helpers import (
    NOW,
    later,
    lesson_proposal,
    log,
    outlooks,
    propose,
    weight_proposal,
)
from tests.portfolio_helpers import BUY, filled_form, record

pytestmark = pytest.mark.usefixtures("restore_logging")


def run(settings: Settings, folder: Path, *, explain: bool = False) -> PipelineResult:
    return run_pipeline(
        settings,
        FakeProvider(scan_bars()),
        directory=folder,
        explain=make_explanation_model if explain else None,
        now=lambda: FRIDAY_EVENING,
    )


def approve_weight(settings: Settings, moment: datetime = NOW, **changes: object) -> int:
    """Approve a hand-made proposal and return its id."""
    [number] = propose(settings, weight_proposal(**changes), moment=moment)
    approve(number, settings, moment)
    return number


def rows(scan: ScanResult) -> dict[str, object]:
    return {row.ticker: row for row in scan.rows}


def figures(result: PipelineResult, settings: Settings) -> tuple[object, ...]:
    """The scan, the backtest and the plan tests of the last run, without time and version."""
    return (
        replace(result.scan, weights_version=0),
        plain(result.backtest),
        newest_plan_tests(settings).tests,
    )


def plain(backtest: BacktestResult) -> BacktestResult:
    definition = replace(backtest.definition, weights_version=0)
    return replace(backtest, created_at=NOW, definition=definition)


def test_without_an_approved_change_nothing_is_different(small: Settings, tmp_path: Path) -> None:
    assert settings_in_effect(small) == small
    first = run(small, tmp_path)
    before = figures(first, small)
    # Proposals that nobody approved change nothing.
    propose(small, weight_proposal(), lesson_proposal())
    assert settings_in_effect(small) == small
    assert figures(run(small, tmp_path), small) == before
    assert (first.scan.weights_version, first.backtest.definition.weights_version) == (0, 0)
    backtest_cached_prices(small, None, tmp_path)
    with closing(AppStore(small.storage.app_db)) as store:
        assert plain(store.latest_backtest()) == plain(first.backtest)
    assert newest_plan_tests(small).tests == before[-1]


def test_an_approved_change_and_its_undoing(small: Settings, tmp_path: Path) -> None:
    before = run(small, tmp_path)
    figures_before = figures(before, small)
    approve_weight(small)
    after = run(small, tmp_path)
    assert (after.scan.weights_version, after.backtest.definition.weights_version) == (1, 1)
    weights = {"entry_trigger": 2.25, "uptrend": 1.0, "volume": 1.0}
    signals = {"entry_trigger": {"P2", "M1", "M2", "M3"}, "uptrend": {"T1"}, "volume": {"V1", "V2"}}
    changed = 0
    for ticker, row in rows(after.scan).items():
        on = {part for part, names in signals.items() if names & set(row.signals)}
        by_hand = 100 * sum(weights[part] for part in on) / 4.25
        assert row.ratings["short_term"].rating == pytest.approx(by_hand)
        old = rows(before.scan)[ticker]
        assert row.ratings["medium_term"] == old.ratings["medium_term"]
        assert row.ratings["long_term"] == old.ratings["long_term"]
        changed += row.ratings["short_term"] != old.ratings["short_term"]
    assert changed

    undo_weight(1, small, NOW)
    restored = run(small, tmp_path)
    assert restored.scan.weights_version == 2
    assert figures(restored, small) == figures_before


def test_the_versions_are_recorded(small: Settings, tmp_path: Path) -> None:
    run(small, tmp_path, explain=True)
    approve_weight(small)
    [lesson] = propose(small, lesson_proposal())
    approve(lesson, small, NOW)
    result = run(small, tmp_path, explain=True)
    # The texts were written again, because a lesson is new.
    assert result.explanations.written == ["AAA", "BBB", "CCC"]
    with closing(HistoryStore(small.storage.app_db)) as store:
        entries = store.entries("AAA")
    versions = [
        (entry.weights_version, entry.lessons_version, entry.own_record_given) for entry in entries
    ]
    assert sorted(versions) == [(0, 0, False), (1, 1, False)]
    with closing(AppStore(small.storage.app_db)) as store:
        assert store.find_run().weights_version == 1
        assert store.latest_scan() == result.scan
        assert store.latest_backtest().definition.weights_version == 1


def test_lessons_and_record_are_part_of_the_document(small: Settings, tmp_path: Path) -> None:
    def document() -> dict[str, object]:
        with closing(ExplanationStore(small.storage.app_db)) as store:
            return json.loads(store.newest_explanation("AAA", FRIDAY).input_document)

    run(small, tmp_path, explain=True)
    first = document()
    assert first["approved_lessons"]["version"] == 0
    assert "own_record" not in first
    [number] = propose(small, lesson_proposal())
    approve(number, small, NOW)
    result = run(small, tmp_path, explain=True)
    assert result.explanations.reused == []
    [given] = document()["approved_lessons"]["lessons"]
    assert given == {
        "number": 1,
        "lesson": "Give a changed analyst rating less weight.",
        "cases": 20,
        "approved_on": "2024-09-02",
    }
    remove_lesson(number, small, NOW)
    # Version 2 is not version 0, so the texts are written again.
    assert run(small, tmp_path, explain=True).explanations.reused == []
    assert document()["approved_lessons"]["lessons"] == []


@dataclass
class Reads:
    """Which weights were read, by which module."""

    seen: list[tuple[str, dict[str, float]]]

    def modules(self) -> set[str]:
        return {module for module, _ in self.seen}


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> Reads:
    """Record every read of the weights of the parts, except by the code that shows both."""
    found = Reads([])
    original = StrategySettings.weights.fget

    def weights(self: StrategySettings) -> dict[str, float]:
        module = sys._getframe(1).f_globals["__name__"]
        values = original(self)
        if not module.startswith(("stock_scanner.learning", "stock_scanner.config")):
            found.seen.append((module, values))
        return values

    monkeypatch.setattr(StrategySettings, "weights", property(weights))
    return found


def test_every_path_that_rates_uses_the_weights_in_effect(
    world: CheckWorld,
    reads: Reads,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Fails for a path that takes the weights of the settings file while a change is approved."""
    settings = brief(world.settings)
    world.settings = settings
    record(settings, "DDD", BUY, filled_form("2024-06-03", "50", "10"), moment=FRIDAY_EVENING)
    # Every weight is changed, so that no list of weights is that of the settings file.
    for strategy in Strategy:
        # A strategy gets one change a month.
        for month, (part, weight) in enumerate(settings.strategies.of(strategy).weights.items()):
            approve_weight(
                settings,
                later(30 * month),
                strategy=strategy,
                part=part,
                old=weight,
                new=weight + 0.25,
            )
    effective = settings_in_effect(settings)
    reads.seen.clear()

    folder, now = world.folder, lambda: FRIDAY_EVENING
    client = TestClient(
        create_app(
            settings,
            make_provider=lambda _: world.prices,
            make_company=lambda _: world.company,
            universe_dir=folder,
            web_dist=folder / "dist",
        ),
        base_url="http://127.0.0.1",
    )
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    paths: dict[str, Callable[[], object]] = {
        "run": lambda: run_pipeline(
            settings, None, company=lambda _: world.company, directory=folder, now=now
        ),
        "backtest": lambda: backtest_cached_prices(settings, None, folder),
        "chance": lambda: fit_chance(settings, None, folder, now=now),
        "review": lambda: review_results(settings, None, None, folder, now=now),
        "check": lambda: world.check("AAA", refresh=True),
        "check of a stock in no list": lambda: world.check("EXTRA", refresh=True),
        "meta": lambda: client.get("/api/meta").raise_for_status(),
        "scan": lambda: client.get("/api/scan/latest"),
        "plans": lambda: client.get("/api/stocks/AAA/plans"),
        "portfolio": lambda: client.get("/api/portfolio").raise_for_status(),
        "alerts": lambda: client.get("/api/alerts").raise_for_status(),
        "backtest shown": lambda: cli.main(["backtest", "show", "--kind", "ratings"]),
        "scan shown": lambda: cli.main(["scan", "show"]),
        "alerts checked": lambda: cli.main(["alerts", "check"]),
    }
    for name, act in paths.items():
        start = len(reads.seen)
        act()
        for module, weights in reads.seen[start:]:
            assert weights in [effective.strategies.of(own).weights for own in Strategy], (
                f"{name}: {module} read weights that are not in effect"
            )
    # The check would prove nothing if these had not read any.
    assert {"stock_scanner.rating", "stock_scanner.api.convert"} <= reads.modules()


def test_a_check_is_made_again_after_an_approval(world: CheckWorld) -> None:
    first = world.check()
    assert world.check().check == first.check
    assert first.check.weights_version == 0
    approve_weight(world.settings)
    second = world.check()
    assert second.check.weights_version == 1
    written = len(world.model.requests)
    assert world.check().check == second.check
    [number] = propose(world.settings, lesson_proposal())
    approve(number, world.settings, NOW)
    world.check()
    assert len(world.model.requests) == written + 1
    document = json.loads(world.model.requests[-1].document)
    assert document["approved_lessons"]["version"] == 1
    with closing(HistoryStore(world.settings.storage.app_db)) as store:
        newest = store.entries("AAA")[0]
    assert (newest.weights_version, newest.lessons_version) == (1, 1)


def test_a_check_is_given_the_record_of_its_model(world: CheckWorld) -> None:
    entries, outcomes = outlooks(30, 12, model="fake-1")
    earlier = [replace(own, target_date=FRIDAY) for own in outcomes]
    log(world.settings, entries, earlier)
    world.check()
    document = json.loads(world.model.requests[-1].document)
    assert document["own_record"]["outlooks"] == 30
    with closing(HistoryStore(world.settings.storage.app_db)) as store:
        assert store.entries("AAA")[0].own_record_given
