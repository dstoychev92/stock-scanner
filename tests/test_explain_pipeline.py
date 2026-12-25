"""The explanation step in the pipeline, in the background job and on the command line."""

import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from stock_scanner import cli
from stock_scanner.api_keys import ApiKeyError
from stock_scanner.config import ExplanationModelSettings, Settings
from stock_scanner.explain.provider import ModelKeyError, ModelRefusalError
from stock_scanner.explain.selection import SelectedModel, make_explanation_model
from stock_scanner.explain.texts import NO_BACKTEST_TEXT, SAMPLE_MARKER, SWITCHED_OFF_TEXT
from stock_scanner.jobs import JobPhase, JobState, PipelineJob
from stock_scanner.pipeline import run_pipeline
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.texts import NO_SCAN_TEXT
from tests.company_helpers import NOW, SOUND, FakeCompanyProvider, news_item
from tests.explain_helpers import USAGE, FakeModel, answer_with
from tests.helpers import FRIDAY, FakeProvider, scan_bars, tune
from tests.test_pipeline import WAIT, Recorder

pytestmark = pytest.mark.usefixtures("restore_logging")

PRICES = ExplanationModelSettings(name="Fake", input_price=400, output_price=500)


def fake(model: FakeModel) -> SelectedModel:
    return SelectedModel("anthropic", "fake-1", "medium", PRICES, model)


def test_explanations_come_last_and_use_the_final_scan(small: Settings, tmp_path: Path) -> None:
    recorder = Recorder()
    company = FakeCompanyProvider(fundamentals={"AAA": SOUND, "BBB": SOUND, "CCC": SOUND})
    result = run_pipeline(
        small,
        FakeProvider(scan_bars()),
        directory=tmp_path,
        company=lambda _: company,
        explain=make_explanation_model,
        observer=recorder,
    )
    phases = [event for event in recorder.events if isinstance(event, JobPhase)]
    assert phases[-3:] == [
        JobPhase.RATING_AGAIN,
        JobPhase.EXPLAINING,
        JobPhase.RECORDING_HISTORY,
    ]
    assert recorder.events.index(JobPhase.EXPLAINING) > recorder.events.index("scan 2")
    assert recorder.events[-2] == (3, 3)
    assert result.notices == []
    assert result.explanations is not None
    assert sorted(result.explanations.written) == ["AAA", "BBB", "CCC"]
    row = result.scan.rows[0]
    with closing(ExplanationStore(small.storage.app_db)) as store:
        record = store.newest_explanation(row.ticker, result.scan.scan_date)
    assert record is not None
    assert record.explanation is not None
    # The first scan had no quality, so its ratings were different ones.
    assert {name: rating.base for name, rating in record.explanation.ratings.items()} == {
        strategy: rating.rating for strategy, rating in row.ratings.items()
    }


def no_key(settings: Settings) -> SelectedModel:
    raise ApiKeyError("ANTHROPIC_API_KEY is not set")


@pytest.mark.parametrize("case", ["none", "off", "no key"])
def test_nothing_is_written(small: Settings, tmp_path: Path, case: str) -> None:
    factories = {"none": None, "off": make_explanation_model, "no key": no_key}
    settings = tune(small, "explain", provider="off")
    recorder = Recorder()
    result = run_pipeline(
        settings,
        FakeProvider(scan_bars()),
        directory=tmp_path,
        explain=factories[case],
        observer=recorder,
    )
    assert JobPhase.EXPLAINING not in recorder.events
    assert result.explanations is None
    expected = ["No explanations were written. ANTHROPIC_API_KEY is not set."]
    assert result.notices == (expected if case == "no key" else [])
    with closing(ExplanationStore(settings.storage.app_db)) as store:
        assert store.day_totals() == []


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (ModelRefusalError("declined"), "No explanation could be written for 1 of the 3 stocks"),
        (ModelKeyError("refused"), "The key of the AI model does not work. Reason: refused."),
    ],
)
def test_problems_become_notices(
    small: Settings, tmp_path: Path, error: Exception, text: str
) -> None:
    with closing(CompanyStore(small.storage.app_db)) as companies:
        for ticker in ("AAA", "BBB", "CCC"):
            companies.add_news(ticker, [news_item(1)], NOW)
    result = run_pipeline(
        small,
        FakeProvider(scan_bars()),
        directory=tmp_path,
        explain=lambda _: fake(FakeModel([error])),
    )
    assert len(result.notices) == 1
    assert text in result.notices[0]
    assert result.scan.rows


def test_background_job_writes_explanations(small: Settings, tmp_path: Path) -> None:
    job = PipelineJob(
        small,
        lambda _: FakeProvider(scan_bars()),
        tmp_path,
        make_explanation_model=make_explanation_model,
    )
    job.start(update_prices=True)
    job.wait(WAIT)
    status = job.status()
    assert status.state == JobState.SUCCEEDED
    with closing(ExplanationStore(small.storage.app_db)) as store:
        assert store.newest_explanation("AAA", FRIDAY) is not None


def test_the_default_settings_never_load_the_sdk() -> None:
    code = (
        "import sys\n"
        "import stock_scanner.cli\n"
        "from stock_scanner.config import REPO_ROOT, load_settings\n"
        "from stock_scanner.explain.selection import make_explanation_model\n"
        "settings = load_settings(local_path=REPO_ROOT / 'none.toml')\n"
        "assert make_explanation_model(settings).provider == 'sample'\n"
        "assert 'anthropic' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


@pytest.fixture
def scanned(
    small: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Settings:
    """The command line on a stored scan with news and without explanations."""
    run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path)
    with closing(CompanyStore(small.storage.app_db)) as companies:
        for ticker in ("AAA", "BBB", "CCC"):
            companies.add_news(ticker, [news_item(1)], NOW)
    monkeypatch.setattr(cli, "load_settings", lambda: small)
    return small


def test_commands_with_samples(scanned: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["explain", "show", "--tickers", "AAA"]) == 1
    assert "AAA: no explanation is stored for the scan of 2024-06-14" in capsys.readouterr().out
    assert cli.main(["explain", "run"]) == 0
    output = capsys.readouterr().out
    assert "written:         3" in output
    assert "3/3 tickers" in output
    assert cli.main(["explain", "run", "--tickers", "aaa"]) == 0
    assert "stored already:  1" in capsys.readouterr().out
    assert cli.main(["explain", "show", "--tickers", "AAA"]) == 0
    output = capsys.readouterr().out
    assert f"*** SAMPLE. {SAMPLE_MARKER} ***" in output
    assert "provider sample" in output
    assert "Base rate: " in output
    assert cli.main(["explain", "status"]) == 0
    output = capsys.readouterr().out
    assert "Provider:      sample" in output
    assert "2.00 USD in and 10.00 USD out per million tokens" in output
    assert "explanations 0.0000 USD of at most 2.0000 USD" in output
    assert "checks       0.0000 USD of at most 1.0000 USD" in output
    assert "written    3, failed   0" in output
    assert "Checks per day: none stored" in output


def test_show_a_claude_explanation_and_a_later_failure(
    scanned: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    model = FakeModel()
    monkeypatch.setattr(cli, "make_explanation_model", lambda _: fake(model))
    assert cli.main(["explain", "run", "--tickers", "AAA"]) == 0
    assert "Cost of this run:  0.5000 USD, 1,000 tokens in, 200 out" in capsys.readouterr().out
    with closing(CompanyStore(scanned.storage.app_db)) as companies:
        companies.add_news("AAA", [news_item(2)], NOW)
    failing = FakeModel([ModelRefusalError("declined", USAGE)])
    monkeypatch.setattr(cli, "make_explanation_model", lambda _: fake(failing))
    assert cli.main(["explain", "run", "--tickers", "AAA"]) == 1
    output = capsys.readouterr().out
    assert "Failed: AAA, declined" in output
    assert "NOTE: No explanation could be written for 1 of the 1 stocks: AAA." in output

    assert cli.main(["explain", "show", "--tickers", "AAA"]) == 0
    output = capsys.readouterr().out
    assert "SAMPLE" not in output
    positions = [
        output.index(text)
        for text in (
            "UTC failed, declined",
            "AAA: explanation for the scan of 2024-06-14",
            "Written by fake-1-dated (provider anthropic)",
            "news -10: The order is small, final ",
            "Why this rating\n  It trends up.",
            "Company quality\n  Sound figures.",
            "What to expect\n",
            "55% that the close in 20 sessions is above today's close.",
            "Base rate: 33.3% of 93 cases",
            "- The market may fall.",
            "Below the level the trend is broken.",
            "One order was won.",
            "- An order was won.",
            "Headline 1 (Wire)",
        )
    ]
    # The source of the adjustment stands at the top too, so only the last text may be earlier.
    assert positions[:-1] == sorted(positions[:-1])
    assert output.count("https://news/1") == 2


def test_run_without_a_key_scan_or_backtest(
    small: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "load_settings", lambda: small)
    assert cli.main(["explain", "run"]) == 1
    assert NO_SCAN_TEXT in capsys.readouterr().out
    assert cli.main(["explain", "show", "--tickers", "AAA"]) == 1
    capsys.readouterr()
    for provider, code, text in (
        ("off", 0, SWITCHED_OFF_TEXT),
        ("anthropic", 1, "ANTHROPIC_API_KEY is not set"),
    ):
        changed = tune(small, "explain", provider=provider)
        monkeypatch.setattr(cli, "load_settings", lambda changed=changed: changed)
        assert cli.main(["explain", "run"]) == code
        assert text in capsys.readouterr().out


def test_run_without_a_backtest(
    scanned: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli.AppStore, "latest_backtest", lambda self: None)
    monkeypatch.setattr(cli.AppStore, "backtest_for_date", lambda self, day: None)
    assert cli.main(["explain", "run"]) == 1
    assert NO_BACKTEST_TEXT in capsys.readouterr().out


@pytest.mark.parametrize("options", [[], ["--no-explain"]])
def test_scan_run_writes_explanations(
    small: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    options: list[str],
) -> None:
    monkeypatch.setattr(cli, "load_settings", lambda: small)
    monkeypatch.setattr(cli, "UNIVERSE_DIR", tmp_path)
    monkeypatch.setattr(cli, "make_price_provider", lambda _: FakeProvider(scan_bars()))
    cli.main(["scan", "run", "--no-company", *options])
    output = capsys.readouterr().out
    assert ("Writing explanations" in output) == (not options)
    assert ("Explanations: 3 stocks" in output) == (not options)
    assert ("--no-explain" in output) == bool(options)


def test_bad_answers_show_the_reason(
    scanned: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = answer_with("outlook.horizon_sessions", 7)
    monkeypatch.setattr(cli, "make_explanation_model", lambda _: fake(FakeModel([bad, bad])))
    assert cli.main(["explain", "run", "--tickers", "AAA"]) == 1
    assert "Failed: AAA, a horizon of 7 sessions" in capsys.readouterr().out
