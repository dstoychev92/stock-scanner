from datetime import timedelta
from pathlib import Path

import pytest
import requests

from stock_scanner import api_keys, cli
from stock_scanner.company import finnhub_provider
from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.company.provider import KeyRefusedError, TemporaryCompanyDataError
from stock_scanner.company.refresh import refresh_figures, utc_now
from stock_scanner.config import REPO_ROOT, Settings, load_settings
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.texts import NO_SCAN_TEXT
from tests.company_helpers import (
    SOUND,
    FakeCompanyProvider,
    FakeProfileProvider,
    earnings_on,
    news_item,
    with_metrics,
)
from tests.helpers import FakeProvider, scan_bars, with_small_universe

KEY = "fake-key-that-must-stay-secret"

pytestmark = pytest.mark.usefixtures("restore_logging")


@pytest.fixture(autouse=True)
def app_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Four stocks, a temporary folder and no key."""
    local = tmp_path / "local.toml"
    local.write_text(
        "[cli]\ncompany_progress_step = 2\ncompany_news = 1\n[company.enrich]\ntop=1\n"
        "[company.finnhub.retry]\nbase_delay_seconds = 0\n"
    )
    settings = load_settings(REPO_ROOT / "config/defaults.toml", local, root=tmp_path)
    settings = with_small_universe(settings, tmp_path)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "UNIVERSE_DIR", tmp_path)
    monkeypatch.setattr(api_keys, "ENV_FILE", tmp_path / ".env")
    monkeypatch.delenv(finnhub_provider.KEY_NAME, raising=False)
    return settings


def use(monkeypatch: pytest.MonkeyPatch, provider: FakeCompanyProvider) -> FakeCompanyProvider:
    monkeypatch.setattr(cli, "make_company_provider", lambda settings: provider)
    return provider


def test_update_status_and_show(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    day = utc_now().date() + timedelta(days=30)
    provider = use(
        monkeypatch,
        FakeCompanyProvider(
            fundamentals={
                "AAA": SOUND,
                "BBB": with_metrics(revenueGrowthTTMYoy=-3.25, peTTM=None, epsTTM=-1.0),
                "CCC": with_metrics(revenueGrowthTTMYoy=None),
            },
            calendar=[earnings_on("AAA", day)],
            news={"AAA": [news_item(1, 5), news_item(2, 1)]},
        ),
    )
    assert cli.main(["company", "update"]) == 0
    output = capsys.readouterr().out
    assert "  2/4 tickers\n  4/4 tickers\n" in output
    assert "  fetched:         3\n  failed:          1\n" in output
    assert "Failed: DDD, nothing known" in output

    assert cli.main(["company", "enrich", "--tickers", "aaa"]) == 0
    output = capsys.readouterr().out
    assert "next 14 days: 0 entries" in output
    assert "Stocks with earnings dates and news: 1 of 1" in output
    assert "News items added: 2" in output

    assert cli.main(["company", "status"]) == 0
    output = capsys.readouterr().out
    assert "Stocks of preset small: 4" in output
    assert "  with figures:    3\n  recent enough:   3 (at most 21 days old)\n" in output
    assert "  due for update:  1\n" in output
    lines = [" ".join(line.split()) for line in output.splitlines()]
    assert "Revenue growth 2 66.67%" in lines
    assert "Debt level 3 100.00%" in lines
    assert "Last download failed: 1" in lines
    assert "1 nothing known" in lines
    assert any(line.startswith("DDD failed 1 times") for line in lines)

    provider.requests.clear()
    assert cli.main(["company", "show", "--tickers", "AAA,bbb,DDD,XXX"]) == 0
    assert provider.requests == []
    output = capsys.readouterr().out
    first, second, last = output.split("AAA: ")[1].replace("DDD: ", "BBB: ").split("BBB: ")
    lines = [" ".join(line.split()) for line in first.splitlines()]
    assert lines[0] == "Alpha (Tech)"
    # Growth 100, P/E 75 (one equal, one with a loss) and 50 for the other seven: 525 / 9.
    assert "Quality rating: 58.3 of 100, 9 of 9 figures available" in lines
    assert "Revenue growth 12.50% 100.0 Whole preset, 2 stocks" in lines
    assert "Free cash flow sign positive 50.0 Whole preset, 3 stocks" in lines
    assert "Price to earnings 25.00 75.0 Whole preset, 3 stocks" in lines
    assert f"Next earnings: {day}" in lines
    assert "Headline 2 (Wire)" in first
    assert "https://news/2" in first
    assert "Headline 1" not in first
    assert "8 of 9 figures available" in second
    assert "loss" in second
    assert "-3.25%" in second
    assert "Next earnings: not known" in second
    assert "News: none stored" in second
    assert "No company figures are stored for this stock. Run 'company update'." in last
    assert "XXX: not in the preset" in last


def test_update_takes_a_limit_and_tickers(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    provider = use(monkeypatch, FakeCompanyProvider(dict.fromkeys(["AAA", "BBB", "BRK.B"], SOUND)))
    assert cli.main(["company", "update", "--preset", "small", "--limit", "2"]) == 0
    assert [request[1] for request in provider.requests] == ["AAA", "BBB"]
    provider.requests.clear()
    assert cli.main(["company", "update", "--limit", "2"]) == 0
    assert provider.requests == []
    assert "up to date:      2" in capsys.readouterr().out
    assert cli.main(["company", "update", "--tickers", "brk-b,AAA"]) == 0
    assert [request[1] for request in provider.requests] == ["BRK.B"]


def test_enrich_takes_the_top_of_the_latest_scan(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    provider = use(monkeypatch, FakeCompanyProvider())
    assert cli.main(["company", "enrich"]) == 1
    assert NO_SCAN_TEXT in capsys.readouterr().out
    monkeypatch.setattr(cli, "make_price_provider", lambda settings: FakeProvider(scan_bars()))
    cli.main(["scan", "run", "--no-company"])
    assert provider.requests == []
    capsys.readouterr()
    assert cli.main(["company", "enrich"]) == 0
    assert "Top 1 of each strategy on" in capsys.readouterr().out
    assert [request[1] for request in provider.requests if request[0] == "news"] == ["AAA"]


def test_show_and_status_without_anything_stored(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["company", "show", "--tickers", "AAA"]) == 1
    assert cli.main(["company", "status"]) == 0
    assert "with figures:    0" in capsys.readouterr().out


@pytest.mark.parametrize("command", [["update"], ["enrich", "--tickers", "AAA"]])
def test_without_a_key_the_command_says_what_to_do(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    assert cli.main(["company", *command]) == 1
    output = capsys.readouterr().out
    assert "FINNHUB_API_KEY is not set" in output
    assert str(tmp_path / ".env") in output


def test_an_aborted_run_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    refused = {"AAA": [KeyRefusedError("bad key")], "": [KeyRefusedError("bad key")]}
    use(monkeypatch, FakeCompanyProvider(failures=refused))
    assert cli.main(["company", "update"]) == 1
    output = capsys.readouterr().out
    assert "ABORTED: bad key" in output
    assert "not attempted:   4" in output
    use(monkeypatch, FakeCompanyProvider(failures={"": [KeyRefusedError("bad key")]}))
    assert cli.main(["company", "enrich", "--tickers", "AAA"]) == 1
    output = capsys.readouterr().out
    assert "ABORTED: bad key" in output
    assert "FAILED, bad key" in output


def refuse(self: requests.Session, url: str, **options: object) -> requests.Response:
    response = requests.Response()
    response.status_code = 401
    response._content = f'{{"error": "bad {KEY}"}}'.encode()
    return response


def break_down(self: requests.Session, url: str, **options: object) -> requests.Response:
    raise requests.ConnectionError(f"cannot send {self.headers}")


@pytest.mark.parametrize("answer", [refuse, break_down])
@pytest.mark.parametrize("command", [["update"], ["enrich", "--tickers", "AAA"]])
def test_the_key_never_appears_in_any_output(
    tmp_path: Path,
    app_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: object,
    command: list[str],
) -> None:
    (tmp_path / ".env").write_text(f"FINNHUB_API_KEY={KEY}\n")
    monkeypatch.setattr(requests.Session, "get", answer)
    assert cli.main(["company", *command]) == 1
    cli.main(["company", "status"])
    captured = capsys.readouterr()
    assert "Stocks of preset" in captured.out
    assert KEY not in captured.out + captured.err
    assert KEY not in app_settings.logging.file.read_text()
    assert KEY.encode() not in app_settings.storage.app_db.read_bytes()


def test_old_figures_are_not_shown(
    app_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    store = CompanyStore(app_settings.storage.app_db)
    long_ago = utc_now() - timedelta(days=22)
    provider = FakeCompanyProvider({"AAA": SOUND})
    refresh_figures(["AAA"], provider, store, app_settings.company, now=lambda: long_ago)
    store.close()
    assert cli.main(["company", "show", "--tickers", "AAA"]) == 1
    assert "The company figures are too old" in capsys.readouterr().out


def test_scan_run_downloads_company_data_and_show_prints_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "make_price_provider", lambda settings: FakeProvider(scan_bars()))
    provider = use(monkeypatch, FakeCompanyProvider({"AAA": SOUND}))
    assert cli.main(["scan", "run"]) == 0
    output = capsys.readouterr().out
    phases = ["Updating prices", "Rating all", "Downloading earnings", "Testing", "Downloading co"]
    assert sorted(phases, key=output.index) == phases
    assert output.index("Stored as run 1") < output.index("Downloading company figures")
    assert output.index("Rating again") < output.index("Stored as run 2")
    assert "Signs only, without a quality rating: 2 of 3 rated stocks" in output
    assert "BBB has no quality rating: No company figures are stored for this stock." in output

    assert cli.main(["scan", "show"]) == 0
    lines = capsys.readouterr().out.splitlines()
    [alpha] = [line for line in lines if "Alpha" in line]
    [beta] = [line for line in lines if "Beta" in line]
    assert "50.0 (9/9)" in alpha
    assert " none  " in beta

    requests = len(provider.requests)
    assert cli.main(["scan", "run", "--no-update", "--no-company"]) == 0
    assert "(--no-company)" in capsys.readouterr().out
    assert len(provider.requests) == requests


def test_profiles_need_no_key(
    capsys: pytest.CaptureFixture[str], yahoo_profiles: FakeProfileProvider
) -> None:
    yahoo_profiles.fail("DDD", TemporaryCompanyDataError("down"))
    assert cli.main(["company", "update"]) == 1
    output = capsys.readouterr().out
    assert "Not downloaded. FINNHUB_API_KEY is not set" in output
    profiles = output.split("Company profiles\n")[1]
    assert "  4/4 tickers\n" in profiles
    assert "  fetched:         3\n  failed:          1\n" in profiles
    assert "Failed: DDD, down" in profiles
    assert [ticker for ticker, _ in yahoo_profiles.requests] == ["AAA", "BBB", "CCC", "DDD"]

    assert cli.main(["company", "status"]) == 0
    status = capsys.readouterr().out.split("Company profiles:\n")[1]
    assert "  with a profile:  3\n  description:     3\n  due for update:  1 (missing" in status
    assert "last one failed: 1\n  DDD          failed 1 times" in status


def test_show_prints_the_profile(
    capsys: pytest.CaptureFixture[str], yahoo_profiles: FakeProfileProvider
) -> None:
    yahoo_profiles.profiles = {"FUND": CompanyProfile(name="Fund", sector="Funds")}
    cli.main(["company", "update", "--tickers", "AAA,FUND"])
    capsys.readouterr()
    assert cli.main(["company", "show", "--tickers", "AAA,FUND,BBB"]) == 0
    first, rest = capsys.readouterr().out.split("FUND: ")
    fund, last = rest.split("BBB: ")
    lines = [" ".join(line.split()) for line in first.splitlines()]
    assert lines[:3] == [
        "AAA: Alpha (Tech)",
        "Maker Corp. makes tools. It sells them in the U.S. and Canada.",
        "Sector Tech",
    ]
    assert "Size by market value Medium-sized company, 3,000,000,000 USD" in lines
    assert "Employees 1,200" in lines
    assert "Website https://maker.example" in lines
    assert "The company profile has no description of the business." in fund
    assert fund.count("Not known") == 5
    assert "Funds\n" in fund
    assert "No company profile is stored. Run 'company update'." in last


def test_scan_run_downloads_profiles_unless_told_not_to(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    yahoo_profiles: FakeProfileProvider,
) -> None:
    monkeypatch.setattr(cli, "make_price_provider", lambda settings: FakeProvider(scan_bars()))
    assert cli.main(["scan", "run", "--no-company"]) == 0
    assert yahoo_profiles.requests == []
    capsys.readouterr()
    assert cli.main(["scan", "run", "--no-update"]) == 0
    assert "Downloading company profiles ...\n  2/4 tickers\n" in capsys.readouterr().out
    assert len(yahoo_profiles.requests) == 4
