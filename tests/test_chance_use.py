"""The chance of gain of single stocks, and its way through storage, runs, checks, CLI and API."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from stock_scanner import cli, pipeline
from stock_scanner.api.app import create_app
from stock_scanner.chance.check import Criterion
from stock_scanner.chance.features import feature_registry
from stock_scanner.chance.fit import ChanceError, ChanceModel
from stock_scanner.chance.horizons import TimeSpan
from stock_scanner.chance.model import stated_chances
from stock_scanner.chance.score import (
    HorizonChance,
    StockChance,
    chance_color,
    chance_reasons,
    day_features,
    rate_chances,
    time_span,
)
from stock_scanner.chance.texts import (
    CHANCE_NOTES,
    NO_MODEL_TEXT,
    SPAN_NAMES,
    chance_text,
    check_text,
    failed_texts,
    span_text,
)
from stock_scanner.config import Settings, load_settings
from stock_scanner.history.entry import LogSource
from stock_scanner.numeric import rounded
from stock_scanner.pipeline import JobPhase, fit_chance, run_pipeline
from stock_scanner.rating import ListOrder, TimingVariant
from stock_scanner.scan import ScanResult, rating_ranks, sort_rows
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.chance_store import ChanceStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.sqlite import open_database
from tests.chance_helpers import brief, quick, random_market, random_model
from tests.check_helpers import STORY, CheckWorld
from tests.helpers import FakeProvider, scan_bars, tune
from tests.test_pipeline import Recorder

NOW = datetime(2024, 6, 15, 8, tzinfo=UTC)


def at(horizon: int, edge: float, *, confirmed: bool = False) -> HorizonChance:
    return HorizonChance(horizon, 50.0 + edge, 50.0, edge, confirmed)


# One stock


@pytest.mark.parametrize(
    ("edges", "expected"),
    [
        ((1.0, 3.0, 2.0, -4.0), TimeSpan.MEDIUM),
        ((2.0, 3.0, 2.0, 3.0), TimeSpan.MEDIUM),  # Of equal ones the shorter.
        ((0.9, 0.0, -3.0, 0.5), None),
        ((0.0, 0.0, 0.0, 1.0), TimeSpan.VERY_LONG),  # Exactly enough.
    ],
)
def test_time_span(edges: tuple[float, ...], expected: TimeSpan | None) -> None:
    horizons = tuple(at(h, edge) for h, edge in zip((5, 20, 60, 252), edges, strict=True))
    assert time_span(horizons, 1.0) == expected


def test_an_unconfirmed_horizon_can_be_the_time_span() -> None:
    horizons = (at(5, 2.0, confirmed=True), at(20, 3.0), at(60, 0.0), at(252, 0.0))
    assert time_span(horizons, 1.0) == TimeSpan.MEDIUM


def test_colour_scale(settings: Settings) -> None:
    ends, colors = settings.chance.color, settings.rating.color
    seen = [chance_color(chance, ends, colors) for chance in (30, 40, 55, 70, 80)]
    assert seen[0] == seen[1]
    assert seen[3] == seen[4]
    assert len(set(seen)) == 3


@pytest.fixture(scope="module")
def model() -> ChanceModel:
    return replace(random_model(module_settings()), id=7)


def module_settings() -> Settings:
    return quick(load_settings(local_path=Path("/no-local-settings.toml")))


def test_chances_of_a_day(model: ChanceModel) -> None:
    settings = module_settings()
    analysis = random_market(settings)
    features = day_features(analysis, analysis.conditions["score"], settings)
    chances = rate_chances(features, model, settings.chance)
    assert list(chances) == list(features.tickers)
    for position, chance in enumerate(chances.values()):
        assert [entry.horizon for entry in chance.horizons] == [2, 5, 10, 20]
        for card, entry in zip(model.scorecards, chance.horizons, strict=True):
            stated = stated_chances(card, features.values[position : position + 1])[0]
            assert entry.chance == rounded(100 * stated, 1)
            assert entry.edge == rounded(entry.chance - entry.base, 1)
            assert entry.confirmed == model.check(card.horizon).confirmed
        shown = {entry.horizon: entry.chance for entry in chance.horizons}
        assert chance.value == shown[chance.horizon]
        assert (chance.span is not None) or chance.horizon == 5
        for reasons, card in zip(chance_reasons(model, chance), model.scorecards, strict=True):
            total = reasons.start + sum(entry.points for entry in reasons.contributions)
            stated = stated_chances(card, features.values[position : position + 1])[0]
            assert total == pytest.approx(100 * stated, abs=1e-9)
            sizes = [abs(entry.points) for entry in reasons.contributions]
            assert sizes == sorted(sizes, reverse=True)
            for entry in reasons.contributions:
                assert entry.value is None or (
                    (entry.lower is None or entry.lower < entry.value)
                    and (entry.upper is None or entry.value <= entry.upper)
                )


def test_a_stock_that_stands_out_nowhere_shows_the_default_horizon(model: ChanceModel) -> None:
    settings = tune(module_settings(), "chance", min_edge_points=100.0)
    analysis = random_market(settings)
    features = day_features(analysis, analysis.conditions["score"], settings)
    for chance in rate_chances(features, model, settings.chance).values():
        assert (chance.span, chance.horizon) == (None, 5)


# Texts


def test_texts(model: ChanceModel, settings: Settings) -> None:
    text = chance_text(TimeSpan.MEDIUM, HorizonChance(20, 57.4, 54.2, 3.2, confirmed=True))
    assert "after about a month in 57 of 100 cases" in text
    assert "over all stocks it is 54 of 100" in text
    assert "not confirm" not in text
    unsure = chance_text(TimeSpan.LONG, at(60, 1.0))
    assert unsure.endswith("The check on later years does not confirm this estimate.")
    assert span_text(TimeSpan.VERY_LONG, settings.chance) == "About a year: 252 trading days."
    assert set(SPAN_NAMES) == set(TimeSpan)
    for check in model.checks:
        sentence = check_text(check, settings.chance)
        assert sentence.startswith("Confirmed" if check.confirmed else "Not confirmed")
        assert ("larger than" in sentence) == (check.pooled.skill < 0)
        assert len(failed_texts(check, settings.chance)) == len(check.failed)
        nothing = replace(check, years=(), pooled=None, failed=tuple(Criterion))
        assert "too short to test" in check_text(nothing, settings.chance)


# Storage


def test_a_model_round_trips_exactly(model: ChanceModel, tmp_path: Path) -> None:
    path = tmp_path / "app.sqlite"
    with closing(ChanceStore(path)) as store:
        assert store.newest() is None
        stored = store.add(model)
        assert stored.id == 1
        assert store.newest("small") == store.model(1) == model
        assert store.newest("other") is store.model(2) is None
        assert store.newest().id == 1
        later = store.add(replace(model, preset="other"))
        assert store.newest() == later
        assert store.newest("small").id == 1
    with closing(sqlite3.connect(path)) as connection:
        for change in (
            "UPDATE chance_models SET preset = 'x'",
            "DELETE FROM chance_models",
            "INSERT OR REPLACE INTO chance_models SELECT * FROM chance_models WHERE id = 1",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                connection.execute(change)


def test_a_database_of_version_11_keeps_its_scans(
    small_scan: tuple[ScanResult, object], tmp_path: Path
) -> None:
    path = tmp_path / "app.sqlite"
    open_database(path, app_store._MIGRATIONS[:11]).close()
    with closing(AppStore(path)) as store:
        store.save_scan(small_scan[0])
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 12
        assert connection.execute("SELECT DISTINCT chance FROM scan_results").fetchall() == [
            (None,)
        ]
    with closing(AppStore(path)) as store:
        assert store.latest_scan() == small_scan[0]
        assert store.stock_chance(1, "AAA") is None


# The order


def test_order_by_chance(small_scan: tuple[ScanResult, object]) -> None:
    first, second, third = small_scan[0].rows
    chance = StockChance(1, 55.0, 20, None, (), {})
    rows = [first, replace(second, chance=chance), replace(third, chance=replace(chance, value=60))]
    assert [row.ticker for row in sort_rows(rows, ListOrder.CHANCE)] == [
        third.ticker,
        second.ticker,
        first.ticker,
    ]
    assert rating_ranks(rows, ListOrder.CHANCE) == {third.ticker: 1, second.ticker: 2}
    tied = [replace(row, chance=chance) for row in rows]
    assert set(rating_ranks(tied, ListOrder.CHANCE).values()) == {1}
    for variant in TimingVariant:
        assert sort_rows(rows, variant) == sort_rows(rows, ListOrder(variant))


# The daily run


def run(
    settings: Settings, folder: Path, moment: datetime = NOW
) -> tuple[pipeline.PipelineResult, Recorder]:
    recorder = Recorder()
    result = run_pipeline(
        settings,
        FakeProvider(scan_bars()),
        directory=folder,
        observer=recorder,
        now=lambda: moment,
    )
    return result, recorder


def models(settings: Settings) -> int:
    with closing(ChanceStore(settings.storage.app_db)) as store:
        newest = store.newest()
        return 0 if newest is None else newest.id


@pytest.fixture
def short(small: Settings) -> Settings:
    return brief(small)


def test_a_run_fits_only_when_due(short: Settings, tmp_path: Path) -> None:
    first, recorder = run(short, tmp_path)
    phase = recorder.events.index(JobPhase.FITTING_CHANCE)
    assert recorder.events[phase - 1 : phase + 2] == [
        "backtest 1",
        JobPhase.FITTING_CHANCE,
        "scan 2",
    ]
    assert first.notices == []
    before, after = recorder.scans
    assert [row.chance for row in before.rows] == [None] * 3
    chances = {row.ticker: row.chance for row in after.rows}
    assert chances["AAA"].value > chances["BBB"].value == chances["CCC"].value
    assert [row.ticker for row in after.rows] == ["AAA", "BBB", "CCC"]
    with closing(AppStore(short.storage.app_db)) as store:
        assert store.latest_scan() == first.scan == after
        assert store.stock_chance(first.run_id, "AAA") == chances["AAA"]
    with closing(HistoryStore(short.storage.app_db)) as store:
        [entry] = store.entries("AAA")
    logged = entry.chance
    assert (logged.model_id, logged.value, logged.span) == (
        1,
        chances["AAA"].value,
        chances["AAA"].span,
    )
    assert logged.horizons == chances["AAA"].horizons

    # The next day the model is applied at once.
    second, recorder = run(short, tmp_path, NOW + timedelta(days=1))
    assert JobPhase.FITTING_CHANCE not in recorder.events
    assert {row.ticker: row.chance for row in second.scan.rows} == chances
    assert (len(recorder.scans), models(short)) == (1, 1)

    # Old: it is still used for the first scan of the run.
    _, recorder = run(short, tmp_path, NOW + timedelta(days=30))
    assert [row.chance.model_id for row in recorder.scans[0].rows] == [1] * 3
    assert [row.chance.model_id for row in recorder.scans[1].rows] == [2] * 3

    # Of other settings: it is not used at all.
    changed = tune(short, "chance", ranges=3)
    _, recorder = run(changed, tmp_path, NOW + timedelta(days=30))
    assert [row.chance for row in recorder.scans[0].rows] == [None] * 3
    assert models(short) == 3


def test_a_failed_fit_is_a_notice(
    short: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> ChanceModel:
        raise ChanceError("nothing to fit")

    monkeypatch.setattr(pipeline, "fit_model", fail)
    result, _ = run(short, tmp_path)
    assert result.notices == ["The chance of gain could not be estimated again: nothing to fit."]
    assert result.scan.rows[0].chance is None
    assert result.logged is not None


# A check on demand


def test_a_check_uses_the_model_of_the_scans(world: CheckWorld) -> None:
    without = world.check("AAA").check.rated
    assert without.chance is None
    world.settings = brief(world.settings)
    world.with_news(EXTRA=[STORY])
    stored = fit_chance(world.settings, directory=world.folder, now=lambda: NOW)
    for ticker in ("AAA", "EXTRA"):  # EXTRA is in no list.
        result = world.check(ticker, refresh=True)
        chance = result.check.rated.chance
        assert chance.model_id == stored.id
        assert chance.value > chance.horizons[0].base
    # The text about AAA is the one from before, so only EXTRA has a new entry.
    with closing(HistoryStore(world.settings.storage.app_db)) as store:
        [entry] = store.entries("EXTRA")
    assert entry.source == LogSource.CHECK_ON_DEMAND
    assert entry.chance.value == chance.value


def test_a_check_and_a_scan_agree(world: CheckWorld) -> None:
    world.settings = brief(world.settings)
    result = run_pipeline(
        world.settings, None, directory=world.folder, now=lambda: NOW - timedelta(hours=1)
    )
    [scanned] = [row.chance for row in result.scan.rows if row.ticker == "AAA"]
    checked = world.check("AAA", refresh=True).check.rated.chance
    assert checked == scanned


# The API


@pytest.fixture
def client(short: Settings, tmp_path: Path) -> TestClient:
    return TestClient(create_app(short, universe_dir=tmp_path), base_url="http://127.0.0.1")


def test_api_without_a_model(client: TestClient, small: Settings, tmp_path: Path) -> None:
    assert client.get("/api/chance").json() == {"detail": NO_MODEL_TEXT}
    assert client.get("/api/stocks/AAA/chance").status_code == 404
    run(small, tmp_path)
    rows = client.get("/api/scan/latest").json()["rows"]
    assert {(row["chance"], row["chance_rank"]) for row in rows} == {(None, None)}
    answer = client.get("/api/stocks/aaa/chance").json()
    assert (answer["chance"], answer["empty"], answer["reasons"]) == (None, NO_MODEL_TEXT, [])
    assert client.get("/api/stocks/DDD/chance").status_code == 404


def test_api_with_a_model(client: TestClient, short: Settings, tmp_path: Path) -> None:
    result, _ = run(short, tmp_path)
    [stock] = [row for row in result.scan.rows if row.ticker == "AAA"]
    row = client.get("/api/scan/latest").json()["rows"][0]
    assert (row["ticker"], row["chance_rank"]) == ("AAA", 1)
    assert set(row["ratings"]) == set(TimingVariant)
    shown = row["chance"]
    assert shown["value"] == stock.chance.value
    assert shown["span_name"] == SPAN_NAMES[stock.chance.span]
    assert [entry["span"] for entry in shown["horizons"]] == list(TimeSpan)
    assert not any(entry["confirmed"] for entry in shown["horizons"])

    answer = client.get("/api/stocks/AAA/chance").json()
    assert (answer["chance"], answer["empty"]) == (shown, None)
    for entry, reasons in zip(stock.chance.horizons, answer["reasons"], strict=True):
        points = sum(item["points"] for item in reasons["contributions"])
        assert reasons["start"] + points == pytest.approx(entry.chance, abs=0.051)
        assert "too short to test" in reasons["check"]
        assert len(reasons["contributions"]) == len(feature_registry(short))

    overview = client.get("/api/chance").json()
    assert (overview["in_use"], overview["notes"]) == (True, CHANCE_NOTES)
    assert [entry["horizon"] for entry in overview["horizons"]] == [1, 2, 3, 5]
    assert overview["horizons"][0]["pooled"] is None
    assert len(overview["horizons"][0]["failed"]) == 3
    groups = overview["base_breakouts"]["groups"]
    assert len(groups) == 12
    assert groups[0]["total"]["gain_share"] == pytest.approx(1 / 3)


def test_api_shows_the_whole_check(model: ChanceModel, client: TestClient, short: Settings) -> None:
    with closing(ChanceStore(short.storage.app_db)) as store:
        store.add(model)
    answer = client.get("/api/chance").json()
    assert answer["in_use"] is False
    for shown, check in zip(answer["horizons"], model.checks, strict=True):
        assert [year["year"] for year in shown["years"]] == [entry.year for entry in check.years]
        assert shown["pooled"]["skill"] == check.pooled.skill
        assert [band["cases"] for band in shown["bands"]] == [band.cases for band in check.bands]
        assert sum(band["cases"] for band in shown["bands"]) == check.pooled.cases


def test_meta(client: TestClient, short: Settings) -> None:
    meta = client.get("/api/meta").json()
    assert meta["default_order"] == "chance"
    assert [entry["id"] for entry in meta["list_ratings"]] == list(ListOrder)
    assert [entry["name"] for entry in meta["list_ratings"]] == [
        "Chance of gain",
        "Good signs",
        "All groups",
    ]
    assert [entry["id"] for entry in meta["chance"]["features"]] == list(feature_registry(short))
    assert [entry["horizon"] for entry in meta["chance"]["spans"]] == [1, 2, 3, 5]
    assert meta["chance"]["notes"] == CHANCE_NOTES


# The commands


def test_commands(short: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    options = cli._build_parser(short)

    def command(*arguments: str) -> tuple[int, str]:
        parsed = options.parse_args(["chance", *arguments])
        code = parsed.command(short, parsed)
        return code, capsys.readouterr().out

    for name in ("show", "status"):
        assert command(name) == (1, f"{NO_MODEL_TEXT} Run 'chance fit'.\n")
    run(short, tmp_path)
    code, output = command("status")
    assert code == 0
    assert "Due now: yes" in output  # The run was in 2024.
    assert output.count("Not confirmed") == 4
    code, output = command("show", "--horizon", "2")
    assert code == 0
    assert "Medium: 2 sessions" in output
    assert "Short: 1 sessions" not in output
    assert "Breakout from a long low base, after 2 sessions" in output
    assert all(note in output for note in CHANCE_NOTES)


def test_chance_show_prints_every_year(
    model: ChanceModel, short: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with closing(ChanceStore(short.storage.app_db)) as store:
        store.add(model)
    options = cli._build_parser(module_settings()).parse_args(["chance", "show"])
    cli._chance_show(short, options)
    output = capsys.readouterr().out
    assert "made with other settings" in output
    for check in model.checks:
        assert check_text(check, short.chance) in output
        for year in check.years:
            assert f"{rounded(year.judgement.brier, 5):.5f}" in output
    assert np.isfinite(model.checks[0].pooled.brier)
    assert model.as_of > date(2000, 1, 1)
