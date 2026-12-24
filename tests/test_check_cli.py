"""The commands `check run` and `check show`."""

import pytest

from stock_scanner import cli
from tests.check_helpers import FRIDAY_EVENING, CheckWorld

pytestmark = pytest.mark.usefixtures("restore_logging")


@pytest.fixture
def command(world: CheckWorld, monkeypatch: pytest.MonkeyPatch) -> CheckWorld:
    """The commands with the sources of the small market and the sample writer."""
    # A command uses the real clock. Here it is told that the Friday of the scan has just ended.
    sources = world.sources()
    monkeypatch.setattr(cli, "load_settings", lambda: world.settings)
    monkeypatch.setattr(cli, "UNIVERSE_DIR", world.folder)
    monkeypatch.setattr(cli, "make_price_provider", lambda _: sources.prices)
    monkeypatch.setattr(cli, "make_company_provider", sources.company)
    real = cli.check_stock

    def on_friday(*args: object, **options: object) -> object:
        return real(*args, **options, now=lambda: FRIDAY_EVENING)

    monkeypatch.setattr(cli, "check_stock", on_friday)
    return world


def test_run_and_show(command: CheckWorld, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["check", "show", "--tickers", "AAA"]) == 1
    assert "AAA: no check is stored" in capsys.readouterr().out

    assert cli.main(["check", "run", "--tickers", "aaa"]) == 0
    output = capsys.readouterr().out
    positions = [
        output.index(text)
        for text in (
            "=== AAA: Alpha (Tech) ===",
            "Checked on 2024-06-14 22:00 UTC.",
            "Prices and signals: close of 2024-06-14",
            "NOTE: The latest price could not be downloaded.",
            "Price reaction to the news of the last 14 days",
            "Next 3 sessions: difference",
            "2024-06-13",
            "not known yet",
            "*** SAMPLE.",
            "What happened",
            "Headline 1",
            "How the price reacted",
            "What to watch",
            "Outlook",
        )
    ]
    assert positions == sorted(positions)

    assert cli.main(["check", "run", "--tickers", "AAA"]) == 0
    assert "Stored check, made on 2024-06-14 22:00 UTC." in capsys.readouterr().out
    assert cli.main(["check", "run", "--tickers", "AAA", "--refresh"]) == 0
    assert "Nothing has changed since 2024-06-14 22:00 UTC" in capsys.readouterr().out
    assert cli.main(["check", "show", "--tickers", "AAA"]) == 0
    assert "What to watch" in capsys.readouterr().out

    assert cli.main(["history", "show", "--tickers", "AAA"]) == 0
    assert "checked on demand" in capsys.readouterr().out


def test_a_bad_ticker_does_not_stop_the_others(
    command: CheckWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["check", "run", "--tickers", "NOPE,DDD"]) == 1
    output = capsys.readouterr().out
    assert "NOPE: There are no prices for NOPE." in output
    assert "Not rated: " in output
    assert "Traceback" not in output
