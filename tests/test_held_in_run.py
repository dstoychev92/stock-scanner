"""The stocks that the user holds in the daily run: always rated, explained and logged.

DDD is in the list but fails its filters, EXTRA is in no list, CCC is the last of the ranked ones.
"""

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from stock_scanner import cli
from stock_scanner.api.app import create_app
from stock_scanner.chance.fit import ChanceModel
from stock_scanner.config import Settings
from stock_scanner.explain.prompt import system_prompt
from stock_scanner.explain.selection import make_explanation_model
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.record import LogReport
from stock_scanner.history.texts import group_text
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.pipeline import PipelineResult, run_pipeline, score_chances
from stock_scanner.portfolio.held import HeldStocks, held_stocks
from stock_scanner.scan import ScanRow, Unranked
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.chance_store import ChanceStore
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.sqlite import open_database
from stock_scanner.strategies import ListOrder
from stock_scanner.texts import HELD_FLAG, NO_RANK_TEXT, PORTFOLIO_FAILED_TEXT
from tests.chance_helpers import brief
from tests.check_helpers import CheckWorld
from tests.company_helpers import (
    SOUND,
    FakeCompanyProvider,
    FakeProfileProvider,
    earnings_on,
    news_item,
    with_metrics,
)
from tests.helpers import FRIDAY, FakeProvider, bars_from_closes, scan_bars, tune
from tests.history_helpers import log_entry
from tests.portfolio_helpers import BUY, SELL, cache_bars, filled_form, record

NOW = datetime(2024, 6, 15, 8, tzinfo=UTC)
SINCE = date(2024, 6, 3)
# Figures with digits that appear nowhere else.
SHARES, PRICE, FEES = "73819", "61.4207", "8.8653"

pytestmark = pytest.mark.usefixtures("restore_logging")


def all_bars() -> dict[str, pd.DataFrame]:
    """The bars of `scan_bars`, and of EXTRA, which rises faster than every stock of the list."""
    extra = bars_from_closes([20.0 * 1.01**day for day in range(300)], start="2023-04-24")
    return {**scan_bars(), "EXTRA": extra.assign(volume=2_000_000.0)}


def company() -> FakeCompanyProvider:
    """Company data in which the figures of DDD and EXTRA are better than those of the list."""
    better = with_metrics(peTTM=1.0, grossMarginTTM=99.0)
    return FakeCompanyProvider(
        fundamentals={"AAA": SOUND, "BBB": SOUND, "CCC": SOUND, "DDD": better, "EXTRA": better},
        calendar=[earnings_on("EXTRA", date(2024, 6, 20))],
        news={"CCC": [news_item(1, 926)], "EXTRA": [news_item(2, 926)]},
    )


@dataclass
class House:
    """A folder with its databases, in which runs are made."""

    settings: Settings
    folder: Path
    bars: dict[str, pd.DataFrame] = field(default_factory=all_bars)
    prices: FakeProvider = field(init=False)
    company: FakeCompanyProvider = field(default_factory=company)
    profiles: FakeProfileProvider = field(default_factory=FakeProfileProvider)

    def __post_init__(self) -> None:
        self.prices = FakeProvider(self.bars)

    def buy(self, *tickers: str, day: date = SINCE) -> None:
        for ticker in tickers:
            if ticker == "EXTRA":
                # A stock in no list can be recorded once its prices are cached.
                cache_bars(self.settings, ticker, self.bars[ticker].iloc[:-3])
            form = filled_form(str(day), PRICE, SHARES, FEES)
            record(self.settings, ticker, BUY, form)

    def sell(self, ticker: str) -> None:
        record(self.settings, ticker, SELL, filled_form("2024-06-13", "70", SHARES))

    def run(self, moment: datetime = NOW, *, update: bool = True) -> PipelineResult:
        return run_pipeline(
            self.settings,
            self.prices if update else None,
            company=lambda _: self.company,
            profiles=lambda _: self.profiles,
            explain=make_explanation_model,
            directory=self.folder,
            now=lambda: moment,
        )

    def entries(self, ticker: str) -> list[LogEntry]:
        with closing(HistoryStore(self.settings.storage.app_db)) as store:
            return store.entries(ticker)

    def document(self, ticker: str) -> dict[str, object] | None:
        """What the writer of the newest explanation of a stock was given."""
        with closing(ExplanationStore(self.settings.storage.app_db)) as store:
            newest = store.newest_explanation(ticker, FRIDAY)
        return None if newest is None else json.loads(newest.input_document)


def tuned(settings: Settings) -> Settings:
    """Settings with a model of the chance of gain and one top stock per strategy, always AAA.

    AAA has the relative strength signal among three stocks, and would lose it to a fourth.
    """
    settings = tune(settings, "signals.relative_strength", top_share=0.34)
    return tune(brief(settings), "company.enrich", top=1)


@pytest.fixture
def house(small: Settings, tmp_path: Path) -> House:
    return House(tuned(small), tmp_path)


def by_ticker(rows: list[ScanRow]) -> dict[str, ScanRow]:
    return {row.ticker: row for row in rows}


# Who is held


def test_nothing_is_recorded(house: House) -> None:
    assert held_stocks(house.settings) == HeldStocks()
    assert not house.settings.storage.portfolio_db.exists()


def test_who_is_held_and_since_when(house: House) -> None:
    house.buy("CCC", "BBB", "AAA", "DDD")
    # Bought again: the first date counts.
    house.buy("CCC", day=date(2024, 6, 10))
    house.sell("BBB")
    # Sold and bought again: a new position.
    house.sell("AAA")
    house.buy("AAA", day=date(2024, 6, 14))
    held = held_stocks(house.settings)
    assert list(held.since.items()) == [
        ("AAA", date(2024, 6, 14)),
        ("CCC", SINCE),
        ("DDD", SINCE),
    ]
    assert held.broken == ()


def break_records(settings: Settings, ticker: str) -> None:
    """Make a recorded purchase smaller than the sale after it, as a split decision can."""
    with closing(sqlite3.connect(settings.storage.portfolio_db)) as connection:
        connection.execute(
            "UPDATE transactions SET shares = '1' WHERE ticker = ? AND kind = 'buy'", (ticker,)
        )
        connection.commit()


def test_a_broken_history_is_not_held_but_noticed(house: House) -> None:
    house.buy("BBB", "CCC")
    house.sell("BBB")
    break_records(house.settings, "BBB")
    assert held_stocks(house.settings) == HeldStocks({"CCC": SINCE}, ("BBB",))
    [notice] = house.run().notices
    assert notice.startswith("The recorded purchases and sales of BBB do not add up")


def test_an_unreadable_portfolio_does_not_stop_a_run(
    house: House, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(_: Settings) -> None:
        raise ValueError(f"bad row: {PRICE}")

    monkeypatch.setattr("stock_scanner.pipeline.held_stocks", fail)
    assert house.run().notices == [PORTFOLIO_FAILED_TEXT]
    assert PRICE not in caplog.text


# Held stocks of the list


def test_a_low_rank_gets_news_a_text_and_an_entry_until_the_sale(house: House) -> None:
    house.run()
    assert (house.entries("CCC"), house.document("CCC")) == ([], None)
    assert ("news", "CCC") not in {request[:2] for request in house.company.requests}

    house.buy("CCC")
    result = house.run(NOW + timedelta(minutes=1))
    assert by_ticker(result.scan.rows)["CCC"].unranked is None
    assert ("news", "CCC") in {request[:2] for request in house.company.requests}
    assert result.explanations is not None
    assert result.logged == LogReport(FRIDAY, top=1, tracked=0, added=1, held=1)
    [entry] = house.entries("CCC")
    assert (entry.top_group, entry.held, group_text(entry)) == (False, True, "held")
    assert entry.explanation is not None
    assert "You have held this stock since 2024-06-03." in entry.explanation.content.why_now
    assert [item.headline for item in entry.headlines] == ["Headline 1"]

    assert entry.held_only

    house.sell("CCC")
    result = house.run(NOW + timedelta(minutes=2))
    assert result.logged == LogReport(FRIDAY, top=1, tracked=0, added=0)
    assert house.entries("CCC") == [entry]


def test_a_held_top_stock_has_both_reasons_and_a_new_text(house: House) -> None:
    first = house.run()
    assert first.explanations is not None
    house.buy("AAA")
    second = house.run(NOW + timedelta(minutes=1))
    assert second.explanations is not None
    # Its input says something new; that of the other stock does not.
    assert second.explanations.written == ["AAA"]
    assert second.logged == LogReport(FRIDAY, top=1, tracked=0, added=1)
    newest, older = house.entries("AAA")
    assert (group_text(newest), group_text(older)) == ("top stock, held", "top stock")
    third = house.run(NOW + timedelta(minutes=2))
    assert third.explanations is not None
    assert third.explanations.written == []


def test_one_that_fails_the_filters_is_rated_without_a_rank(house: House) -> None:
    house.buy("DDD")
    result = house.run()
    [row] = result.scan.unranked
    assert (row.ticker, row.name, row.sector) == ("DDD", "Delta", "Tech")
    assert row.unranked == Unranked(outside_list=False, failed_filters=["traded_value"])
    assert row.quality is not None
    # The model was fitted to stocks that pass the filters.
    assert row.chance is None
    assert result.scan.excluded == []
    assert result.scan.counts.excluded_by_reason["traded_value"] == 1
    [entry] = house.entries("DDD")
    assert (entry.held, entry.exclusion_reasons) == (True, ())
    assert entry.explanation is not None
    assert result.notices == []


def test_a_tracked_stock_that_is_held_stays_in_the_figures(house: House) -> None:
    calendar = MarketCalendar(house.settings.market)
    with closing(HistoryStore(house.settings.storage.app_db)) as store:
        store.add_entries([log_entry("CCC", calendar.session_before(FRIDAY, 1))])
    house.buy("CCC")
    assert house.run().logged == LogReport(FRIDAY, top=1, tracked=1, added=2)
    newest = house.entries("CCC")[0]
    assert (group_text(newest), newest.held_only) == ("tracked, held", False)


# Held stocks outside the list


def test_one_outside_the_list_is_an_extra_row(house: House) -> None:
    house.buy("EXTRA")
    result = house.run()
    assert "EXTRA" in {ticker for request in house.prices.requests for ticker in request.tickers}
    [row] = result.scan.unranked
    assert (row.ticker, row.unranked) == ("EXTRA", Unranked(outside_list=True, failed_filters=[]))
    # The bars that were cached before the run ended three sessions earlier.
    assert row.close == pytest.approx(all_bars()["EXTRA"]["close"].iloc[-1])
    # It is stronger than the whole list.
    assert "R1" in row.signals
    assert row.quality is not None
    assert row.chance is not None
    assert row.earnings is not None
    assert row.earnings.date == date(2024, 6, 20)
    assert ("EXTRA", True) in house.profiles.requests or ("EXTRA", False) in house.profiles.requests
    [entry] = house.entries("EXTRA")
    assert (group_text(entry), entry.explanation is not None) == ("held", True)
    assert [item.headline for item in entry.headlines] == ["Headline 2"]
    with closing(AppStore(house.settings.storage.app_db)) as store:
        assert store.latest_scan() == result.scan
    # From the next run on it has the name of its profile.
    [again] = house.run(NOW + timedelta(days=1)).scan.unranked
    assert (again.name, again.sector) == ("Maker Corporation", "Industrials")

    house.sell("EXTRA")
    after = house.run(NOW + timedelta(days=1, minutes=1))
    assert (after.scan.unranked, after.scan.excluded[0].ticker) == ([], "DDD")


def test_it_can_fail_the_filters_too(house: House) -> None:
    house.bars["EXTRA"] = house.bars["EXTRA"].iloc[-30:].assign(volume=1.0)
    house.buy("EXTRA")
    [row] = house.run().scan.unranked
    assert row.unranked == Unranked(outside_list=True, failed_filters=["traded_value", "history"])
    assert row.chance is None


def test_without_prices_it_is_a_notice(house: House) -> None:
    house.buy("EXTRA")
    del house.prices.bars["EXTRA"]
    result = house.run()
    assert result.update is not None
    assert not result.update.unsuccessful
    assert result.scan.unranked == []
    stocks = {stock.ticker: stock for stock in result.scan.excluded}
    assert (stocks["EXTRA"].reasons, stocks["EXTRA"].outside_list) == (["stale"], True)
    assert "You hold EXTRA, but it could not be rated: no price on the scan date." in result.notices
    [entry] = house.entries("EXTRA")
    assert (entry.held, entry.exclusion_reasons) == (True, ("stale",))
    with closing(AppStore(house.settings.storage.app_db)) as store:
        assert store.latest_scan() == result.scan


def test_a_newer_bar_does_not_move_its_date(house: House) -> None:
    house.buy("EXTRA")
    first = house.run()
    longer = bars_from_closes([20.0 * 1.01**day for day in range(303)], start="2023-04-24")
    cache_bars(house.settings, "EXTRA", longer.assign(volume=2_000_000.0))
    second = house.run(NOW + timedelta(minutes=1), update=False)
    assert second.scan.scan_date == FRIDAY
    assert second.scan.unranked[0].ratings == first.scan.unranked[0].ratings
    assert second.scan.unranked[0].details == first.scan.unranked[0].details


# Nobody else's numbers


def model_of(settings: Settings) -> ChanceModel:
    with closing(ChanceStore(settings.storage.app_db)) as store:
        model = store.newest()
    assert model is not None
    return model


def without_id(entry: LogEntry) -> LogEntry:
    """An entry without the id of its explanation: those of the held stocks are written first."""
    assert entry.explanation is not None
    return replace(entry, explanation=replace(entry.explanation, record_id=0))


def test_held_stocks_change_nothing_about_the_others(
    house: House, tmp_path_factory: pytest.TempPathFactory
) -> None:
    folder = tmp_path_factory.mktemp("without")
    (folder / "small.csv").write_text((house.folder / "small.csv").read_text())
    other_files = house.settings.storage.model_copy(
        update={
            name: folder / getattr(house.settings.storage, name).name
            for name in ("price_db", "app_db", "portfolio_db", "lock_dir")
        }
    )
    without = House(house.settings.model_copy(update={"storage": other_files}), folder)
    house.buy("DDD", "EXTRA")
    for moment in (NOW, NOW + timedelta(days=1)):
        held, plain = house.run(moment), without.run(moment)
        assert {row.ticker for row in held.scan.unranked} == {"DDD", "EXTRA"}
        assert replace(held.scan, unranked=[], excluded=plain.scan.excluded) == plain.scan
        created = plain.backtest.created_at
        assert replace(held.backtest, created_at=created) == plain.backtest
        assert held.plan_tests == plain.plan_tests
        assert model_of(house.settings) == model_of(without.settings)
        assert score_chances(house.settings) == score_chances(without.settings)
    for ticker in ("AAA", "BBB", "CCC"):
        ours, theirs = house.entries(ticker), without.entries(ticker)
        assert [without_id(entry) for entry in ours] == [without_id(entry) for entry in theirs]
        assert house.document(ticker) == without.document(ticker)


def test_held_stocks_never_reach_the_backtest(
    house: House, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = []
    for name in ("run_backtest", "run_plan_tests", "fit_model"):
        original = getattr(__import__("stock_scanner.pipeline", fromlist=[name]), name)

        def spy(analysis, *rest, _original=original):  # noqa: ANN001, ANN002, ANN202
            seen.append((set(analysis.bars), set(analysis.signals.eligible.columns)))
            return _original(analysis, *rest)

        monkeypatch.setattr(f"stock_scanner.pipeline.{name}", spy)
    house.buy("EXTRA", "DDD")
    house.run()
    members = {"AAA", "BBB", "CCC", "DDD"}
    assert seen == [(members, members)] * 3


# Privacy


def secrets() -> list[str]:
    """Every way in which a figure of the recorded position could appear."""
    shares, price, fees = float(SHARES), float(PRICE), float(FEES)
    amounts = [shares * price, shares * price + fees, price + fees / shares]
    amounts += [shares * close for close in (50.0, 399.0)]
    amounts += [amounts[3] - amounts[1], amounts[4] - amounts[1]]
    texts = [SHARES, f"{int(shares):,}", PRICE, FEES, "61.42", "8.87"]
    for amount in amounts:
        texts += [f"{amount:.2f}", f"{amount:,.2f}"]
        # Two digits alone would also be found in other numbers.
        texts += [f"{amount:.0f}", f"{amount:,.0f}"] if amount > 1000 else []
    return texts


def assert_private(text: str) -> None:
    assert [secret for secret in secrets() if secret in text] == []


def test_a_run_tells_nothing_but_the_date(house: House, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    house.buy("AAA", "CCC", "DDD", "EXTRA")
    result = house.run()
    for ticker in ("AAA", "CCC", "DDD", "EXTRA"):
        document = house.document(ticker)
        assert document is not None
        assert document["held_since"] == "2024-06-03"
        assert_private(json.dumps(document))
    assert "held_since" not in (house.document("BBB") or {})
    assert_private(system_prompt(house.settings))
    assert_private(" ".join(result.notices))
    assert "recorded transaction" in caplog.text
    assert_private(caplog.text)
    # Nor does the database of the app have any of it.
    with closing(sqlite3.connect(house.settings.storage.app_db)) as connection:
        assert_private("\n".join(connection.iterdump()))


# The check on demand


def test_a_check_is_told_that_a_stock_is_held(
    world: CheckWorld, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    world.check()
    plain = world.model.requests[-1]
    assert "held_since" not in plain.document
    assert len(world.model.requests) == 1
    world.check()
    assert len(world.model.requests) == 1

    record(world.settings, "AAA", BUY, filled_form(str(SINCE), PRICE, SHARES, FEES))
    # The stored check was written for someone who does not own it.
    world.check()
    asked = world.model.requests[-1]
    assert len(world.model.requests) == 2
    assert json.loads(asked.document)["held_since"] == "2024-06-03"
    assert_private(asked.document + asked.system_prompt)
    assert_private(caplog.text)
    with closing(HistoryStore(world.settings.storage.app_db)) as store:
        newest = store.entries("AAA")[0]
    assert (newest.held, group_text(newest)) == (True, "checked on demand")
    world.check()
    assert len(world.model.requests) == 2


# Storage


def test_a_database_of_version_15_keeps_its_rows(house: House, tmp_path: Path) -> None:
    result = house.run()
    newest, old = house.settings.storage.app_db, tmp_path / "old.sqlite"
    with closing(open_database(old, app_store._MIGRATIONS[:15])) as connection:
        connection.execute("ATTACH ? AS new", (str(newest),))
        for table in ("scan_runs", "scan_results", "history_log"):
            columns = ", ".join(
                row["name"] for row in connection.execute(f"PRAGMA main.table_info({table})")
            )
            connection.execute(
                f"INSERT INTO main.{table} ({columns}) SELECT {columns} FROM new.{table}"
            )
        connection.commit()
    with closing(AppStore(old)) as store:
        assert store.latest_scan() == result.scan
    with closing(HistoryStore(old)) as store:
        assert store.entries("AAA") == house.entries("AAA")
        assert not store.entries("AAA")[0].held
    with closing(sqlite3.connect(old)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 16


# The web API


@pytest.fixture
def client(house: House) -> Iterator[TestClient]:
    app = create_app(
        house.settings,
        make_provider=lambda _: house.prices,
        universe_dir=house.folder,
        web_dist=house.folder / "dist",
    )
    with TestClient(app, base_url="http://127.0.0.1:8321") as served:
        yield served


def rows_of(client: TestClient) -> dict[str, dict]:
    return {row["ticker"]: row for row in client.get("/api/scan/latest").json()["rows"]}


def test_a_purchase_shows_at_once(house: House, client: TestClient) -> None:
    house.run()
    assert {row["held_since"] for row in rows_of(client).values()} == {None}
    house.buy("BBB", "DDD")
    body = client.get("/api/scan/latest").json()
    assert [row["held_since"] for row in body["rows"]] == [None, "2024-06-03", None]
    [excluded] = body["excluded"]
    assert (excluded["ticker"], excluded["held_since"]) == ("DDD", "2024-06-03")
    by_date = client.get("/api/scan/by-date/2024-06-14").json()
    assert by_date == body
    house.sell("BBB")
    assert rows_of(client)["BBB"]["held_since"] is None


def test_rows_without_a_rank(house: House, client: TestClient) -> None:
    house.buy("DDD", "EXTRA")
    house.run()
    body = client.get("/api/scan/latest").json()
    assert [row["ticker"] for row in body["rows"]] == ["AAA", "BBB", "CCC", "EXTRA", "DDD"]
    rows = rows_of(client)
    assert rows["AAA"]["unranked"] is None
    assert rows["EXTRA"]["unranked"] == {"outside_list": True, "failed_filters": []}
    assert rows["DDD"]["unranked"] == {"outside_list": False, "failed_filters": ["traded_value"]}
    for order in ListOrder:
        places = [
            row["best"] if order is ListOrder.BEST else row["ratings"][order]
            for row in body["rows"]
        ]
        assert [place["rank"] is None for place in places] == [False] * 3 + [True] * 2
        assert sorted(place["position"] for place in places[:3]) == [1, 2, 3]
        assert sorted(place["position"] for place in places[3:]) == [4, 5]
    assert (body["counts"]["members"], body["counts"]["rated"]) == (4, 3)

    chance = client.get("/api/stocks/DDD/chance").json()
    assert chance["empty"].startswith("This stock fails the filters")
    assert client.get("/api/stocks/EXTRA/chance").json()["empty"] is None
    assert client.get("/api/stocks/EXTRA/explanation").json()["can_write"]
    assert not client.get("/api/stocks/DDD/explanation").json()["can_write"]


def test_the_names_of_the_marks(client: TestClient) -> None:
    held = client.get("/api/meta").json()["held"]
    assert held["held"]["name"] == HELD_FLAG.name
    assert held["no_rank"] == NO_RANK_TEXT
    assert all(held[name]["description"] for name in ("held", "outside_list", "fails_filters"))


# The commands


@pytest.fixture
def commands(house: House, monkeypatch: pytest.MonkeyPatch) -> House:
    monkeypatch.setattr(cli, "load_settings", lambda: house.settings)
    monkeypatch.setattr(cli, "UNIVERSE_DIR", house.folder)
    monkeypatch.setattr(cli, "make_price_provider", lambda _: house.prices)
    return house


def test_scan_show_and_history_show(commands: House, capsys: pytest.CaptureFixture[str]) -> None:
    commands.buy("AAA", "DDD", "EXTRA")
    commands.run()
    capsys.readouterr()
    assert cli.main(["scan", "show"]) == 0
    lines = capsys.readouterr().out.splitlines()
    ranked, unranked = (
        lines[: lines.index(f"{NO_RANK_TEXT}:")],
        lines[lines.index(f"{NO_RANK_TEXT}:") :],
    )
    [alpha] = [line for line in ranked if " AAA " in line]
    assert alpha.endswith("[HELD since 2024-06-03]")
    assert [line.split()[:2] for line in unranked[1:3]] == [["-", "EXTRA"], ["-", "DDD"]]
    assert unranked[3] == "EXTRA: Not in the scanned list"
    assert unranked[4].startswith("DDD: Fails the filters: ")
    assert not any("HELD" in line for line in ranked if " BBB " in line)

    assert cli.main(["history", "show", "--tickers", "EXTRA,AAA"]) == 0
    text = capsys.readouterr().out
    assert "2024-06-14  held, close" in text
    assert "2024-06-14  top stock, held, close" in text
    cli.main(["history", "status"])
    assert "held besides:                  2" in capsys.readouterr().out
    assert cli.main(["history", "log"]) == 0
    assert "0 entries added for 1 top stocks, 2 held besides and 0 tracked" in (
        capsys.readouterr().out
    )
    cli.main(["chance", "show", "--tickers", "DDD"])
    assert "This stock fails the filters of the scan." in capsys.readouterr().out


def test_prices_update_includes_them(commands: House, capsys: pytest.CaptureFixture[str]) -> None:
    def requested() -> set[str]:
        asked = {name for request in commands.prices.requests for name in request.tickers}
        commands.prices.requests.clear()
        return asked

    commands.buy("EXTRA")
    cli.main(["prices", "update", "--limit", "1"])
    assert "EXTRA" not in requested()
    assert cli.main(["prices", "update"]) == 0
    assert "EXTRA" in requested()
    assert "EXTRA" not in capsys.readouterr().err
