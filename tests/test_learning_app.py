"""Decisions, storage, the review in a run, the web API and the commands."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stock_scanner import cli
from stock_scanner.api.app import create_app
from stock_scanner.config import REPO_ROOT, Settings, load_settings
from stock_scanner.explain.guidance import RecordBand
from stock_scanner.explain.schema import Direction
from stock_scanner.explain.selection import make_explanation_model
from stock_scanner.history.entry import LogEntry
from stock_scanner.learning.decide import (
    DecisionError,
    UnknownItemError,
    approve,
    reject,
    remove_lesson,
    undo_weight,
)
from stock_scanner.learning.in_effect import settings_in_effect
from stock_scanner.learning.lessons import LessonProposal
from stock_scanner.learning.proposals import DecisionKind, Proposal, is_actionable
from stock_scanner.learning.summary import Miss
from stock_scanner.learning.texts import (
    LEARNING_NOTES,
    NO_REVIEW_TEXT,
    NOTHING_WAITING_TEXT,
    REVIEW_GOING_ON_TEXT,
    REVIEW_RUNNING_TEXT,
    miss_text,
)
from stock_scanner.locks import PIPELINE_LOCK, LockHeldError, file_lock
from stock_scanner.pipeline import JobPhase, PipelineResult, run_pipeline
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.learning_store import LearningStore
from stock_scanner.storage.sqlite import open_database
from stock_scanner.strategies import Strategy
from stock_scanner.track_record.texts import band_name
from tests.check_helpers import FRIDAY_EVENING
from tests.helpers import FakeProvider, scan_bars
from tests.history_helpers import log_entry, outcome
from tests.learning_helpers import (
    NOW,
    backtest_of,
    empty_review,
    later,
    lesson_proposal,
    live_figures_of,
    log,
    propose,
    stored_proposal,
    weight_proposal,
)
from tests.test_pipeline import Recorder

pytestmark = pytest.mark.usefixtures("restore_logging")

FEW = [
    pytest.param(weight_proposal(on=19, off=400), id="weight, 19 cases on"),
    pytest.param(weight_proposal(on=400, off=19), id="weight, 19 cases off"),
    pytest.param(lesson_proposal(19), id="lesson, 19 cases"),
    pytest.param(lesson_proposal(500, is_sample=True), id="sample lesson"),
]


def short_trigger(settings: Settings) -> float:
    effective = settings_in_effect(settings).strategies.of(Strategy.SHORT_TERM)
    return effective.weights["entry_trigger"]


def lessons_in_use(settings: Settings) -> list[int]:
    with closing(LearningStore(settings.storage.app_db)) as store:
        newest = store.newest_lessons()
        return [] if newest is None else [entry.id for entry in newest.lessons]


# The check of the stage: nothing from fewer than 20 cases can be approved, by any path


@pytest.mark.parametrize("proposal", FEW)
def test_a_proposal_from_few_cases_is_never_approved(
    small: Settings,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    proposal: Proposal,
) -> None:
    assert not is_actionable(proposal, small.learning)
    [number] = propose(small, proposal)
    stored = stored_proposal(small, number)
    assert (stored.actionable, stored.is_waiting) == (False, False)

    # The rule itself
    with pytest.raises(DecisionError, match="cases; 20 are needed|sample"):
        approve(number, small, NOW)

    # The web API
    body = client.get("/api/learning").json()
    kind = "lesson_proposals" if isinstance(proposal, LessonProposal) else "weight_proposals"
    [shown] = body[kind]
    assert (shown["actionable"], shown["is_waiting"], body["waiting"]) == (False, False, 0)
    assert shown["not_actionable_text"]
    assert client.get("/api/learning/count").json() == {"waiting": 0}
    for action in ("approve", "reject"):
        response = client.post(f"/api/learning/proposals/{number}/{action}", json={})
        assert response.status_code == 409

    # The commands
    monkeypatch.setattr(cli, "load_settings", lambda: small)
    assert cli.main(["learn", "approve", "--id", str(number)]) == 1
    capsys.readouterr()
    cli.main(["learn", "show"])
    assert "Waits for you" not in capsys.readouterr().out

    # The store and the database itself
    with closing(LearningStore(small.storage.app_db)) as store:
        assert (store.waiting_count(), store.weights_versions(), store.lessons_versions()) == (
            0,
            [],
            [],
        )
    with closing(sqlite3.connect(small.storage.app_db)) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="cannot be approved"):
            connection.execute(
                "INSERT INTO learning_decisions (proposal_id, decided_at, decision)"
                " VALUES (?, '2024-09-02', 'approved')",
                (number,),
            )
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            connection.execute(
                "INSERT INTO learning_proposals"
                " (review_id, kind, actionable, is_sample, fewest_cases, document)"
                " VALUES (1, 'weight', 1, 0, 19, '{}')"
            )
        with pytest.raises(sqlite3.IntegrityError, match="only with an approved proposal"):
            connection.execute(
                "INSERT INTO weight_versions VALUES"
                " (1, 'x', 'approved', ?, NULL, 'short_term', 'volume', 1, 3, '{}')",
                (number,),
            )
    assert short_trigger(small) == 2.0
    assert lessons_in_use(small) == []


def test_a_stored_flag_alone_does_not_make_a_proposal_actionable(small: Settings) -> None:
    """A row that claims to be actionable is judged again by its own figures."""
    propose(small)
    with closing(sqlite3.connect(small.storage.app_db)) as connection:
        document = '{"kind":"news_kind","value":"v","value_name":"V","text":"T","why":"W",'
        document += '"cases":19,"true_share":0.4,"mean_probability":0.6,"gap":-0.2}'
        connection.execute(
            "INSERT INTO learning_proposals"
            " (review_id, kind, actionable, is_sample, fewest_cases, document)"
            " VALUES (1, 'lesson', 1, 0, 20, ?)",
            (document,),
        )
        connection.commit()
    with pytest.raises(DecisionError, match="only 19 cases"):
        approve(1, small, NOW)


@pytest.mark.parametrize(
    "changes",
    [
        {"new": 2.5},  # More than one step.
        {"new": 1.75},  # The wrong way.
        {"backtest": backtest_of(load_settings(REPO_ROOT / "config/defaults.toml"), -0.2)
         .parts[Strategy.SHORT_TERM]["volume"]},
        {"live": live_figures_of(40, 40, -0.5)},
        {"live": live_figures_of(40, 40, 0.5, 5.0)},  # Not clear.
        {"live": live_figures_of(40, 40, 0.5, dates=9)},  # Too few scan dates.
    ],
)  # fmt: skip
def test_a_proposal_against_the_rule_is_not_actionable(
    small: Settings, client: TestClient, changes: dict[str, object]
) -> None:
    proposal = weight_proposal()
    proposal = replace(
        proposal, **{"new_weight" if name == "new" else name: own for name, own in changes.items()}
    )
    [number] = propose(small, proposal)
    with pytest.raises(DecisionError, match="does not meet the rule"):
        approve(number, small, NOW)
    response = client.post(f"/api/learning/proposals/{number}/approve", json={})
    assert response.status_code == 409


# Decisions


def test_approving_and_taking_back(small: Settings) -> None:
    [number] = propose(small, weight_proposal())
    assert "weight changed from 2 to 2.25" in approve(number, small, NOW)
    assert short_trigger(small) == 2.25
    with pytest.raises(DecisionError, match="was approved already"):
        approve(number, small, NOW)
    with pytest.raises(DecisionError, match="was approved already"):
        reject(number, small, NOW)
    [second] = propose(small, weight_proposal(old=2.25, new=2.5), moment=later(31))
    approve(second, small, later(31))
    assert short_trigger(small) == 2.5
    with pytest.raises(DecisionError, match="Take that one back first"):
        undo_weight(1, small, later(32))
    undo_weight(2, small, later(32))
    assert short_trigger(small) == 2.25
    with pytest.raises(DecisionError, match="taken back already"):
        undo_weight(2, small, later(32))
    undo_weight(1, small, later(32))
    effective = settings_in_effect(small)
    assert effective.strategies.weights_version == 4
    assert effective.strategies.of(Strategy.SHORT_TERM) == small.strategies.of(Strategy.SHORT_TERM)
    for unknown in (3, 9):
        with pytest.raises(UnknownItemError):
            undo_weight(unknown, small, NOW)


def test_changes_of_other_parts_stay(small: Settings) -> None:
    first, second = propose(
        small, weight_proposal(), weight_proposal(part="volume", old=1.0, new=1.25)
    )
    approve(first, small, NOW)
    approve(second, small, later(30))
    undo_weight(1, small, later(30))
    assert settings_in_effect(small).strategies.of(Strategy.SHORT_TERM).weights == {
        "entry_trigger": 2.0,
        "uptrend": 1.0,
        "volume": 1.25,
    }


def test_one_change_of_a_strategy_at_a_time(small: Settings) -> None:
    trigger, volume, other = propose(
        small, weight_proposal(), weight_proposal(part="volume", old=1.0, new=1.25),
        weight_proposal(strategy=Strategy.MEDIUM_TERM, part="uptrend"),
    )  # fmt: skip
    approve(trigger, small, NOW)
    refusal = "'Entry trigger' in the same strategy was changed on 2024-09-02.*from 2024-10-02 on"
    with pytest.raises(DecisionError, match=refusal):
        approve(volume, small, later(29))
    approve(other, small, NOW)  # Another strategy
    # Taking a change back is always possible, and starts the pause again.
    undo_weight(1, small, later(29))
    with pytest.raises(DecisionError, match="from 2024-10-31 on"):
        approve(volume, small, later(58))
    assert "from 1 to 1.25" in approve(volume, small, later(59))


def test_api_refuses_a_second_change_of_a_strategy(small: Settings, client: TestClient) -> None:
    trigger, volume = propose(
        small, weight_proposal(), weight_proposal(part="volume", old=1.0, new=1.25)
    )
    assert client.post(f"/api/learning/proposals/{trigger}/approve", json={}).status_code == 200
    response = client.post(f"/api/learning/proposals/{volume}/approve", json={})
    assert response.status_code == 409
    assert "one change at a time" in response.text


def test_a_stored_proposal_without_scan_dates_is_refused(
    small: Settings, client: TestClient
) -> None:
    propose(small, weight_proposal())
    with closing(sqlite3.connect(small.storage.app_db)) as connection:
        connection.execute(
            "INSERT INTO learning_proposals"
            " (review_id, kind, actionable, is_sample, fewest_cases, document)"
            " SELECT review_id, kind, actionable, is_sample, fewest_cases,"
            " json_remove(document, '$.live.by_date') FROM learning_proposals"
        )
        connection.commit()
    assert stored_proposal(small, 2).content.live.by_date.dates == 0
    with pytest.raises(DecisionError, match="does not meet the rule"):
        approve(2, small, NOW)
    assert client.post("/api/learning/proposals/2/approve", json={}).status_code == 409


def test_a_proposal_for_another_weight_than_the_one_in_effect(small: Settings) -> None:
    [number] = propose(small, weight_proposal(old=2.25, new=2.5))
    with pytest.raises(DecisionError, match="made for a weight of 2.25, but it is 2 now"):
        approve(number, small, NOW)
    assert short_trigger(small) == 2.0


def test_rejecting_changes_nothing(small: Settings) -> None:
    [number] = propose(small, weight_proposal())
    assert reject(number, small, NOW) == f"Rejected proposal {number}. Nothing changes."
    assert short_trigger(small) == 2.0
    with pytest.raises(DecisionError, match="was rejected already"):
        approve(number, small, NOW)
    with pytest.raises(UnknownItemError):
        reject(99, small, NOW)


def test_an_outdated_proposal_cannot_be_approved(small: Settings) -> None:
    [number] = propose(small, weight_proposal())
    with closing(LearningStore(small.storage.app_db)) as store:
        store.add_review(empty_review(small, later(30)), [], [number], small.learning)
        assert store.waiting_count() == 0
    assert stored_proposal(small, number).decision.kind is DecisionKind.OUTDATED
    with pytest.raises(DecisionError, match="outdated"):
        approve(number, small, later(31))


def test_lessons_and_their_file(small: Settings) -> None:
    first, second = propose(small, lesson_proposal(), lesson_proposal(30, text="Second."))
    path = small.learning.lessons_file
    assert not path.exists()
    approve(first, small, NOW)
    approve(second, small, NOW)
    assert lessons_in_use(small) == [first, second]
    text = path.read_text(encoding="utf-8")
    assert "Version 2, 2024-09-02" in text
    assert "1. Give a changed analyst rating less weight." in text
    assert "2. Second." in text
    remove_lesson(first, small, later(1))
    assert lessons_in_use(small) == [second]
    assert "analyst rating less weight" not in path.read_text(encoding="utf-8")
    with pytest.raises(UnknownItemError, match="No lesson with the number"):
        remove_lesson(first, small, later(1))
    with closing(LearningStore(small.storage.app_db)) as store:
        assert [version.version for version in store.lessons_versions()] == [3, 2, 1]


def test_a_lesson_counts_also_without_its_file(small: Settings) -> None:
    small.learning.lessons_file.mkdir(parents=True)
    [number] = propose(small, lesson_proposal())
    assert "could not be written" in approve(number, small, NOW)
    assert lessons_in_use(small) == [number]


def test_the_record_is_append_only(small: Settings) -> None:
    weight, lesson = propose(small, weight_proposal(), lesson_proposal())
    approve(weight, small, NOW)
    approve(lesson, small, NOW)
    tables = (
        "learning_reviews", "learning_proposals", "learning_decisions", "weight_versions",
        "lesson_versions",
    )  # fmt: skip
    with closing(sqlite3.connect(small.storage.app_db)) as connection:
        for table in tables:
            column = connection.execute(f"SELECT * FROM {table}").description[1][0]
            for change in (
                f"UPDATE {table} SET {column} = {column}",
                f"DELETE FROM {table}",
                f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
            ):
                with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                    connection.execute(change)


def test_a_review_round_trips(small: Settings) -> None:
    review = empty_review(small)
    with closing(LearningStore(small.storage.app_db)) as store:
        stored = store.add_review(review, [], [], small.learning)
        assert (store.newest_review(), stored.id) == (stored, 1)
        # Without a live case it does not count as the last one.
        assert store.newest_counted_review_time() is None
        store.add_review(replace(review, first_day=NOW.date()), [], [], small.learning)
        later_one = replace(review, reviewed_at=later(1))
        store.add_review(later_one, [], [], small.learning)
        assert store.newest_counted_review_time() == NOW


# The migration


def test_a_database_of_version_16_keeps_its_rows(
    small: Settings, small_scan: tuple[object, object], tmp_path: Path
) -> None:
    newest, old = small.storage.app_db, tmp_path / "old.sqlite"
    with closing(AppStore(newest)) as store:
        store.save_scan(small_scan[0])
        store.save_backtest(small_scan[1])
    with closing(HistoryStore(newest)) as store:
        store.add_entries([log_entry("AAA")])
    with closing(open_database(old, app_store._MIGRATIONS[:16])) as connection:
        connection.execute("ATTACH ? AS new", (str(newest),))
        for table in (
            "scan_runs", "scan_results", "backtest_runs", "backtest_statistics", "history_log",
        ):  # fmt: skip
            columns = ", ".join(
                row["name"] for row in connection.execute(f"PRAGMA main.table_info({table})")
            )
            connection.execute(
                f"INSERT INTO main.{table} ({columns}) SELECT {columns} FROM new.{table}"
            )
        connection.commit()
    with closing(AppStore(old)) as store:
        assert store.latest_scan() == small_scan[0]
        assert store.find_run().weights_version == 0
        assert store.latest_backtest() == small_scan[1]
        assert store.latest_backtest().definition.weights_version == 0
    with closing(HistoryStore(old)) as store:
        [entry] = store.entries("AAA")
    assert entry == log_entry("AAA")
    assert (entry.weights_version, entry.lessons_version, entry.own_record_given) == (0, 0, False)
    with closing(sqlite3.connect(old)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 17


# The daily run


def run(
    settings: Settings, folder: Path, moment: datetime = FRIDAY_EVENING
) -> tuple[PipelineResult, list[object]]:
    recorder = Recorder()
    result = run_pipeline(
        settings,
        FakeProvider(scan_bars()),
        directory=folder,
        explain=make_explanation_model,
        observer=recorder,
        now=lambda: moment,
    )
    return result, recorder.events


def decided_entry() -> tuple[LogEntry, object]:
    """An entry of the week before, and its outcome."""
    friday = FRIDAY_EVENING.date()
    entry = log_entry("AAA", friday.replace(day=7))
    return entry, outcome("AAA", entry.scan_date, 5, 1.5, friday)


def test_a_run_makes_a_due_review_after_the_log(small: Settings, tmp_path: Path) -> None:
    result, events = run(small, tmp_path)
    assert (result.review, JobPhase.REVIEWING in events) == (None, False)
    entry, known = decided_entry()
    log(small, [entry], [known])
    result, events = run(small, tmp_path)
    assert events[-2:] == [JobPhase.RECORDING_HISTORY, JobPhase.REVIEWING]
    assert result.review.id == 1
    [uptrend, *_] = [part for part in result.review.parts if part.part == "uptrend"]
    assert (uptrend.live.on.cases, uptrend.live.on.mean_return_percent) == (1, 1.5)
    assert result.notices == []
    # Not again for a month.
    result, events = run(small, tmp_path)
    assert (result.review, JobPhase.REVIEWING in events) == (None, False)
    result, _ = run(small, tmp_path, FRIDAY_EVENING.replace(month=7, day=14))
    assert result.review.id == 2


def test_a_review_without_a_live_case_does_not_delay_the_next(
    small: Settings, client: TestClient, tmp_path: Path
) -> None:
    run(small, tmp_path)
    body = client.post("/api/learning/review", json={}).json()
    assert (body["review"]["id"], body["next_review"]) == (1, None)
    assert body["next_review_text"].startswith("A scan run makes it as soon as the outcome")
    # What no review can use does not make one due: no return, or a stock only held.
    entry, known = decided_entry()
    held = log_entry("BBB", entry.scan_date, held=True, held_only=True)
    log(
        small,
        [entry, held],
        [
            outcome("AAA", entry.scan_date, 5, None, known.target_date),
            outcome("BBB", entry.scan_date, 5, 1.5, known.target_date),
        ],
    )
    assert run(small, tmp_path)[0].review is None
    log(small, [replace(entry, ticker="CCC")], [replace(known, ticker="CCC")])
    assert run(small, tmp_path)[0].review.id == 2
    body = client.get("/api/learning").json()
    assert body["next_review"].startswith("2024-07-14")
    assert "as soon as" not in body["next_review_text"]


@pytest.mark.parametrize("broken", ["backtest_parts", "store_review", "review_is_due"])
def test_a_failed_review_is_a_notice(
    small: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise ValueError("broken")

    entry, known = decided_entry()
    log(small, [entry], [known])
    monkeypatch.setattr(f"stock_scanner.pipeline.{broken}", fail)
    result, _ = run(small, tmp_path)
    assert result.review is None
    [notice] = result.notices
    assert notice == "The review of the results failed: broken. The next run retries."
    assert result.logged.added == 3


# The web API


@pytest.fixture
def client(small: Settings, tmp_path: Path) -> TestClient:
    app = create_app(
        small,
        make_provider=lambda _: FakeProvider(scan_bars()),
        universe_dir=tmp_path,
        web_dist=tmp_path / "dist",
    )
    return TestClient(app, base_url="http://127.0.0.1")


def test_api_before_the_first_review(client: TestClient) -> None:
    body = client.get("/api/learning").json()
    assert (body["review"], body["no_review_text"]) == (None, NO_REVIEW_TEXT)
    assert (body["weights_version"], body["lessons_version"], body["waiting"]) == (0, 0, 0)
    assert body["notes"] == LEARNING_NOTES
    assert body["own_record"]["given"] is False
    assert "samples" in body["own_record"]["text"]
    assert all(own["weight"] == own["default"] for own in body["weights"])
    # There are no prices to review yet.
    assert client.post("/api/learning/review", json={}).status_code == 409


def test_api_review(small: Settings, client: TestClient, tmp_path: Path) -> None:
    run(small, tmp_path)
    assert client.post("/api/learning/review").status_code == 422
    body = client.post("/api/learning/review", json={}).json()
    review = body["review"]
    assert "Review 1 is stored." in body["message"]
    assert "No outcome of a logged stock is known yet" in review["text"]
    parts = {(own["strategy"], own["part"]): own for own in review["parts"]}
    assert len(parts) == 12
    trigger = parts["short_term", "entry_trigger"]
    assert (trigger["verdict"], trigger["weight"], trigger["horizon"]) == ("too_few_cases", 2.0, 5)
    assert "No logged stock has a known outcome" in trigger["text"].replace(
        "no logged", "No logged"
    )
    assert (trigger["live_dates"], trigger["live_judged_difference"]) == (0, None)
    assert (trigger["live_standard_error"], trigger["live_is_clear"]) == (None, None)
    assert parts["long_term", "quality"]["backtest"] is None
    [lesson] = body["lesson_proposals"]
    assert (lesson["is_sample"], lesson["actionable"]) == (True, False)
    with file_lock(small.storage.lock_dir / PIPELINE_LOCK, wait=False):
        assert client.post("/api/learning/review", json={}).status_code == 409


def test_api_decisions(small: Settings, client: TestClient) -> None:
    weight, other, lesson = propose(
        small, weight_proposal(), weight_proposal(part="volume", old=1.0, new=1.25),
        lesson_proposal(),
    )  # fmt: skip
    assert client.get("/api/learning/count").json() == {"waiting": 3}
    body = client.post(f"/api/learning/proposals/{weight}/approve", json={}).json()
    assert (body["waiting"], body["weights_version"]) == (2, 1)
    assert body["message"].startswith("Approved.")
    [changed] = [own for own in body["weights"] if own["weight"] != own["default"]]
    assert (changed["part"], changed["weight"], changed["default"]) == ("entry_trigger", 2.25, 2.0)
    [version] = body["weights_versions"]
    assert (version["version"], version["can_be_undone"]) == (1, True)
    assert client.post(f"/api/learning/proposals/{weight}/approve", json={}).status_code == 409
    body = client.post(f"/api/learning/proposals/{other}/reject", json={}).json()
    assert {own["id"]: own["decision"] for own in body["weight_proposals"]} == {
        weight: "approved",
        other: "rejected",
    }
    body = client.post(f"/api/learning/proposals/{lesson}/approve", json={}).json()
    [used] = body["lessons"]
    assert (used["id"], used["content"]["cases"]) == (lesson, 20)
    # What the screens show about the ratings follows.
    meta = client.get("/api/meta").json()
    [short] = [own for own in meta["strategies"] if own["id"] == "short_term"]
    shares = {own["id"]: own["weight"] for own in short["components"]}
    assert shares["entry_trigger"] == pytest.approx(2.25 / 4.25)

    body = client.post("/api/learning/weights/1/undo", json={}).json()
    assert (body["weights_version"], short_trigger(small)) == (2, 2.0)
    body = client.delete(f"/api/learning/lessons/{lesson}").json()
    assert (body["lessons"], body["lessons_version"]) == ([], 2)
    for request in (
        client.post("/api/learning/proposals/99/approve", json={}),
        client.post("/api/learning/proposals/99/reject", json={}),
        client.post("/api/learning/weights/99/undo", json={}),
        client.delete("/api/learning/lessons/99"),
    ):
        assert request.status_code == 404
    assert client.post("/api/learning/weights/1/undo", json={}).status_code == 409


def test_api_evidence_and_questions(small: Settings, client: TestClient) -> None:
    """A proposal brings its own figures, and what an approval does is said before it."""
    [weight, lesson, few] = propose(
        small, weight_proposal(), lesson_proposal(), weight_proposal(on=19, part="volume")
    )
    body = client.get("/api/learning").json()
    first, second = body["weight_proposals"]
    assert (first["id"], first["live_dates"], first["enough_dates"]) == (weight, 10, True)
    assert first["live_judged_difference"] == 0.5
    assert first["live_standard_error"] == pytest.approx(0.2 / 10**0.5)
    assert first["live"]["on"]["enough_cases"] is True
    assert (first["backtest"]["good_years"], first["backtest"]["counted_years"]) == (11, 11)
    assert first["change_text"] == "raise its weight from 2 to 2.25"
    question = first["approve_question"]
    assert question.startswith("Entry trigger, short-term: raise its weight from 2 to 2.25.")
    assert "short-term ratings from the next scan run on" in question
    assert "a check of a single stock uses the changed weight at once" in question
    assert (second["id"], second["is_waiting"]) == (few, False)
    assert second["live"]["on"]["enough_cases"] is False
    [shown] = body["lesson_proposals"]
    assert "from now on" in shown["approve_question"]
    assert body["nothing_waiting_text"] is None
    assert body["weights_text"] == "Version 0, as in the settings file."
    assert body["lessons_text"] == "Version 0, no lesson in use."
    assert body["no_changes_text"] == "No weight was ever changed."

    client.post(f"/api/learning/proposals/{weight}/approve", json={})
    body = client.post(f"/api/learning/proposals/{lesson}/approve", json={}).json()
    assert body["weights_text"] == "Version 1: 1 weight differs from the settings file."
    assert body["lessons_text"] == "Version 1, 1 lesson in use."
    assert body["no_changes_text"] is None
    assert body["nothing_waiting_text"] == NOTHING_WAITING_TEXT
    assert [own["part"] for own in body["weights"] if own["is_changed"]] == ["entry_trigger"]
    [version] = body["weights_versions"]
    assert "from 2 to 2.25 is taken back" in version["undo_question"]
    assert "no longer given" in body["lessons"][0]["remove_question"]
    body = client.post("/api/learning/weights/1/undo", json={}).json()
    assert [own["undo_question"] for own in body["weights_versions"]] == [None, None]


def test_api_marks_samples_once(small: Settings, client: TestClient, tmp_path: Path) -> None:
    run(small, tmp_path)
    body = client.post("/api/learning/review", json={}).json()
    [lesson] = body["lesson_proposals"]
    assert "Sample text" not in str(lesson)
    assert lesson["text"].startswith("Here would be what the AI model should")
    assert "samples written by code" in body["review"]["lessons_text"]


def test_api_says_that_a_review_runs(
    small: Settings, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page that is loaded during a review shows it, and a second one is refused."""
    during = []

    def slow(*_: object, **__: object) -> object:
        during.append(client.get("/api/learning").json()["review_running"])
        during.append(client.post("/api/learning/review", json={}))
        raise LockHeldError("pipeline")

    monkeypatch.setattr("stock_scanner.api.routes.review_results", slow)
    refused = client.post("/api/learning/review", json={})
    running, second = during
    assert running is True
    assert (second.status_code, second.json()["detail"]) == (409, REVIEW_GOING_ON_TEXT)
    assert (refused.status_code, refused.json()["detail"]) == (409, REVIEW_RUNNING_TEXT)
    # Also after a failure the next one can start.
    assert client.get("/api/learning").json()["review_running"] is False


def test_a_miss_and_a_band_in_words() -> None:
    miss = Miss(
        scan_date=NOW.date(), ticker="AAA", direction=Direction.ABOVE, probability_percent=80,
        horizon_sessions=20, return_percent=-7.5, outlook_reason="r", news_adjustment=5,
        news_reason="n",
    )  # fmt: skip
    assert miss_text(miss) == "80% that the close 20 sessions later is above that day's close."
    assert band_name(RecordBand(20, 60, 70, 25, 14)) == "60 to under 70%"


# The commands


def test_commands(
    small: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "load_settings", lambda: small)
    monkeypatch.setattr(cli, "UNIVERSE_DIR", tmp_path)

    def printed(*arguments: str, code: int = 0) -> str:
        assert cli.main(["learn", *arguments]) == code
        return capsys.readouterr().out

    out = printed("show")
    assert NO_REVIEW_TEXT in out
    assert "'learn review' makes one now." in out
    assert "No review:" in printed("review", code=1)
    assert "No lesson" in printed("lessons")
    run(small, tmp_path)
    out = printed("review")
    assert "Entry trigger, short-term: no logged stock has a known outcome after 5 sessions" in out
    assert "No proposal: only 0 live cases" in out
    assert "  1: Sample text, not written by the AI model." in out
    assert "is a sample and cannot be approved" in out
    assert LEARNING_NOTES[0] in out

    weight, lesson = propose(small, weight_proposal(), lesson_proposal(), moment=later(1))
    out = printed("show")
    assert f"'learn approve --id {weight}'" in out
    assert "Proposals that wait for you: 2" in printed("status")
    printed("approve", "--id", str(weight))
    printed("approve", "--id", str(lesson))
    out = printed("status")
    assert "Entry trigger, short-term: 2.25 instead of 2" in out
    assert "Take back: 'learn undo --id 1'" in out
    assert "Lessons: version 1, 1 in use" in out
    assert "Give a changed analyst rating" in printed("lessons")
    printed("undo", "--id", "1")
    assert "as in the settings file" in printed("status")
    printed("undo", "--id", "1", code=1)
    printed("reject", "--id", str(weight), code=1)
    assert "No lesson" in printed("lessons", "--remove", str(lesson))
    assert cli.main(["explain", "status"]) == 0
    assert "Requests for lessons per day: none stored" in capsys.readouterr().out
