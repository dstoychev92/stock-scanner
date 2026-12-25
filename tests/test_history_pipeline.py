"""The history in the pipeline, in the background job and on the command line."""

import json
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from stock_scanner import cli
from stock_scanner.config import Settings
from stock_scanner.explain.selection import SAMPLE_PROVIDER, make_explanation_model
from stock_scanner.history.fill import FillReport
from stock_scanner.history.record import LogReport
from stock_scanner.jobs import JobPhase, JobState, PipelineJob
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.pipeline import run_pipeline
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.texts import NO_SCAN_TEXT
from stock_scanner.track_record.texts import TRACK_RECORD_NOTES
from tests.helpers import FRIDAY, FakeProvider, bars_from_closes, scan_bars, tune
from tests.history_helpers import log_entry, outcome, written
from tests.test_pipeline import WAIT, Recorder

pytestmark = pytest.mark.usefixtures("restore_logging")

# Five sessions before the Friday of the scan.
EARLIER = date(2024, 6, 7)


def longer_bars() -> dict[str, pd.DataFrame]:
    """The bars of `scan_bars` and of EXTRA, which is not in the preset."""
    extra = bars_from_closes([200.0 + day for day in range(300)], start="2023-04-24")
    return {**scan_bars(), "EXTRA": extra}


def test_a_run_logs_its_top_stocks_last(small: Settings, tmp_path: Path) -> None:
    recorder = Recorder()
    result = run_pipeline(
        small,
        FakeProvider(scan_bars()),
        directory=tmp_path,
        explain=make_explanation_model,
        observer=recorder,
    )
    assert recorder.events[-1] == JobPhase.RECORDING_HISTORY
    # There was nothing to fill in yet.
    assert JobPhase.FILLING_OUTCOMES not in recorder.events
    assert result.logged == LogReport(FRIDAY, top=3, tracked=0, added=3)
    assert result.outcomes == FillReport(0, 0)
    with closing(HistoryStore(small.storage.app_db)) as store:
        [entry] = store.entries("AAA")
    assert entry.run_id == result.run_id
    assert entry.explanation is not None
    assert entry.explanation.is_sample

    again = run_pipeline(small, None, directory=tmp_path, explain=make_explanation_model)
    assert again.logged == LogReport(FRIDAY, top=3, tracked=0, added=0)
    assert again.explanations is not None
    # Logging the day did not change what the explanations are given.
    assert len(again.explanations.reused) == 3


def test_a_run_without_explanations_is_logged(small: Settings, tmp_path: Path) -> None:
    result = run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    assert result.logged is not None
    assert result.logged.added == 3
    with closing(HistoryStore(small.storage.app_db)) as store:
        assert store.entries("AAA")[0].explanation is None


def test_outcomes_are_filled_in_before_the_explanations(small: Settings, tmp_path: Path) -> None:
    old = written(80, horizon=5, rates=())
    with closing(HistoryStore(small.storage.app_db)) as store:
        store.add_entries(
            [log_entry("AAA", EARLIER, old), log_entry("EXTRA", EARLIER, top_group=False)]
        )
    recorder = Recorder()
    provider = FakeProvider(longer_bars())
    result = run_pipeline(
        small,
        provider,
        directory=tmp_path,
        explain=make_explanation_model,
        observer=recorder,
    )
    assert result.outcomes == FillReport(2, 0)
    phases = [event for event in recorder.events if isinstance(event, JobPhase)]
    assert phases[-3:] == [
        JobPhase.FILLING_OUTCOMES,
        JobPhase.EXPLAINING,
        JobPhase.RECORDING_HISTORY,
    ]
    # A logged stock outside the preset gets prices as long as it waits for an outcome.
    assert "EXTRA" in {ticker for request in provider.requests for ticker in request.tickers}
    assert "EXTRA" not in {row.ticker for row in result.scan.rows}
    with closing(ExplanationStore(small.storage.app_db)) as store:
        record = store.newest_explanation("AAA", FRIDAY)
    assert record is not None
    [past] = json.loads(record.input_document)["history"]
    # 394 to 399
    assert past["assessment"]["outcome"] == {"return_percent": 1.27, "direction_came_true": True}


@pytest.mark.parametrize(
    ("broken", "text"),
    [
        ("fill_outcomes", "could not be filled in. The next run tries again. Reason: disk full."),
        ("log_scan", "The history log could not be written. Reason: disk full."),
    ],
)
def test_problems_become_notices(
    small: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: str, text: str
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise OSError("disk full")

    with closing(HistoryStore(small.storage.app_db)) as store:
        store.add_entries([log_entry("AAA", EARLIER)])
    monkeypatch.setattr(f"stock_scanner.pipeline.{broken}", fail)
    recorder = Recorder()
    result = run_pipeline(
        small,
        FakeProvider(scan_bars()),
        directory=tmp_path,
        explain=make_explanation_model,
        observer=recorder,
    )
    [notice] = result.notices
    assert notice.endswith(text)
    assert notice in recorder.events
    assert result.explanations is not None
    assert (result.logged is None) == (broken == "log_scan")
    assert (result.outcomes is None) == (broken == "fill_outcomes")


def test_the_background_job_logs_too(small: Settings, tmp_path: Path) -> None:
    job = PipelineJob(small, lambda _: FakeProvider(scan_bars()), tmp_path)
    job.start(update_prices=True)
    assert job.wait(WAIT).state == JobState.SUCCEEDED
    with closing(HistoryStore(small.storage.app_db)) as store:
        assert store.entry_count() == 3


# The command line


@pytest.fixture
def app(small: Settings, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setattr(cli, "load_settings", lambda: small)
    return small


def test_commands_without_anything(app: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["history", "log"]) == 1
    assert NO_SCAN_TEXT in capsys.readouterr().out
    assert cli.main(["history", "show", "--tickers", "AAA"]) == 1
    assert "AAA: nothing is logged" in capsys.readouterr().out
    assert cli.main(["history", "status"]) == 0
    assert "Entries in the history log: 0" in capsys.readouterr().out
    assert cli.main(["track", "show"]) == 0
    output = capsys.readouterr().out
    assert "0 logged, 0 scored, 0 waiting" in output
    assert "No outcome is known yet." in output


def test_log_the_stored_scan(
    app: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_pipeline(app, FakeProvider(scan_bars()), directory=tmp_path)
    with closing(HistoryStore(app.storage.app_db)) as store:
        store.add_entries([log_entry("BBB", EARLIER)])
    assert cli.main(["explain", "run"]) == 0
    capsys.readouterr()
    assert cli.main(["history", "log"]) == 0
    output = capsys.readouterr().out
    assert "scan of 2024-06-14: 3 entries added for 3 top stocks and 0 tracked" in output
    assert "Outcomes filled in: 1, will stay unknown: 0" in output
    assert cli.main(["history", "log"]) == 0
    assert "0 entries added" in capsys.readouterr().out

    assert cli.main(["history", "status"]) == 0
    output = capsys.readouterr().out
    assert "Entries in the history log: 7" in output
    assert "after   5 sessions: 1 filled in, 0 will stay unknown, 3 waiting" in output
    assert "the next is decided on 2024-06-24" in output  # over Juneteenth


def test_show_the_entries_of_a_stock(app: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    later = datetime(2024, 6, 7, 23, 0, tzinfo=UTC)
    with closing(HistoryStore(app.storage.app_db)) as store:
        store.add_entries(
            [
                log_entry("AAA", EARLIER, written(80, points=-10), logged_at=later),
                log_entry(
                    "AAA",
                    ratings={},
                    exclusion_reasons=("not_in_scan",),
                    close=None,
                    top_group=False,
                    explanation=None,
                ),
                log_entry(
                    "BBB", explanation=written(provider=SAMPLE_PROVIDER, model=SAMPLE_PROVIDER)
                ),
            ]
        )
        store.add_outcomes(
            [
                outcome("AAA", EARLIER, 5, 1.254, FRIDAY),
                outcome("AAA", EARLIER, 20, None),
            ]
        )
    assert cli.main(["history", "show", "--tickers", "AAA,BBB,CCC"]) == 0
    output = capsys.readouterr().out
    parts = [
        "AAA: AAA Inc. (Tech), entries: 2",
        "2024-06-14  tracked, no close",
        "Not rated: Not among the scanned stocks",
        "2024-06-07  top stock, close 100.00, logged 2024-06-07 23:00 UTC",
        "Short-term: base 50.0, news -10, final 40.0",
        "Strategy: Long-term",
        "Active signals: T1 V1",
        "Outlook by m-dated: 80% that the close in 20 sessions is above today's close.",
        "Base rate: 55.0% of 412 cases",
        "After 5 sessions: +1.25% by 2024-06-14",
        "After 20 sessions: will stay unknown, the prices end before that day",
        "BBB: BBB Inc.",
        "*** SAMPLE.",
        "CCC: nothing is logged",
    ]
    positions = [output.index(part) for part in parts]
    assert positions == sorted(positions)
    # All three horizons of two entries, and one of the third.
    assert output.count("not known yet") == 7


def test_show_the_track_record(
    app: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = tune(app, "track_record", min_cases=2)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    calendar = MarketCalendar(app.market)
    days = [calendar.session_before(FRIDAY, count) for count in (40, 41, 42)]
    with closing(HistoryStore(app.storage.app_db)) as store:
        store.add_entries(
            log_entry("AAA", day, written(probability, points=points))
            for day, probability, points in zip(days, (80, 65, 65), (5, 0, 0), strict=True)
        )
        store.add_outcomes(
            outcome("AAA", day, change=change)
            for day, change in zip(days, (2.0, 3.0, -1.0), strict=True)
        )
    assert cli.main(["track", "show"]) == 0
    output = capsys.readouterr().out
    lines = [" ".join(line.split()) for line in output.splitlines()]
    assert "20 sessions 3 logged, 3 scored, 0 waiting" in lines
    assert "AI model 3 66.67% 70.00% 0.195" in lines
    assert "Base rate on the same cases 3 66.67% 55.00% 0.236" in lines
    assert "AI model, 60 to under 70% 2 50.00%" in lines
    assert "AI model, 80 to under 90% 1 100.00% too few to judge by (fewer than 2 cases)" in lines
    assert "Zero 2 +1.00% 50.00%" in lines
    assert "Above zero 1 +2.00% 100.00% too few to judge by (fewer than 2 cases)" in lines
    assert "Below zero 0 - - too few to judge by (fewer than 2 cases)" in lines
    assert "Short-term 3 unknown +0.00" in lines
    for note in TRACK_RECORD_NOTES:
        assert note in output


def test_scan_run_prints_what_was_logged(
    app: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "UNIVERSE_DIR", tmp_path)
    monkeypatch.setattr(cli, "make_price_provider", lambda _: FakeProvider(scan_bars()))
    assert cli.main(["scan", "run", "--no-company"]) == 0
    output = capsys.readouterr().out
    assert output.index("Writing explanations ...") < output.index("Recording the history ...")
    assert "3 entries added for 3 top stocks" in output


def test_late_outlooks_on_the_command_line(
    app: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # The scan of a Friday, logged on Monday before and after the close at 20:00 UTC.
    before = datetime(2024, 6, 17, 19, 59, tzinfo=UTC)
    after = datetime(2024, 6, 17, 20, 0, tzinfo=UTC)
    with closing(HistoryStore(app.storage.app_db)) as store:
        store.add_entries(
            [
                log_entry("AAA", explanation=written(), logged_at=before),
                log_entry("BBB", explanation=written(), logged_at=after),
            ]
        )
    line = "Outlooks of AI models logged late and not counted: 1"
    why = "counts only if it was logged before the close of the next session after its scan date"
    for command in (["history", "status"], ["track", "show"]):
        assert cli.main(command) == 0
        output = capsys.readouterr().out
        assert line in output
        assert why in output
    assert "1 logged, 0 scored, 1 waiting, 1 logged late and not counted" in output

    assert cli.main(["history", "show", "--tickers", "AAA"]) == 0
    assert "LATE" not in capsys.readouterr().out
    assert cli.main(["history", "show", "--tickers", "BBB"]) == 0
    output = capsys.readouterr().out
    assert "logged 2024-06-17 20:00 UTC, LOGGED LATE" in output
    assert why in output

    # The rule is about AI models: a sample never counts, whenever it was logged.
    sample = written(provider=SAMPLE_PROVIDER, model=SAMPLE_PROVIDER)
    with closing(HistoryStore(app.storage.app_db)) as store:
        store.add_entries([log_entry("CCC", explanation=sample, logged_at=after)])
    assert cli.main(["history", "show", "--tickers", "CCC"]) == 0
    assert "LATE" not in capsys.readouterr().out
