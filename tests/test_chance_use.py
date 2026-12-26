"""The chance of gain of single stocks, and its way through storage, runs, checks, CLI and API."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stock_scanner import cli, pipeline
from stock_scanner.api.app import create_app
from stock_scanner.api.schemas import ChanceJudgementOut
from stock_scanner.chance.check import Criterion
from stock_scanner.chance.features import feature_registry
from stock_scanner.chance.fit import ChanceError, ChanceModel, next_fit
from stock_scanner.chance.horizons import TimeSpan
from stock_scanner.chance.model import stated_chances
from stock_scanner.chance.score import (
    HorizonChance,
    chance_reasons,
    day_features,
    rate_chances,
    time_span,
)
from stock_scanner.chance.texts import (
    CHANCE_NOTES,
    EVIDENCE_NOTE,
    NO_MODEL_TEXT,
    SPAN_NAMES,
    chance_text,
    check_text,
    evidence_text,
    failed_texts,
    next_fit_text,
    span_text,
)
from stock_scanner.config import Settings, load_settings
from stock_scanner.history.entry import LogSource
from stock_scanner.numeric import rounded
from stock_scanner.pipeline import JobPhase, fit_chance, run_pipeline
from stock_scanner.scan import ScanResult
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.chance_store import ChanceStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.sqlite import open_database
from stock_scanner.strategies import Strategy
from tests.chance_helpers import FITTED, brief, quick, random_market, random_model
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


# Texts


def test_what_a_chance_means(model: ChanceModel) -> None:
    check = model.checks[2]
    bad = replace(check.pooled, brier=0.26, reference_brier=0.25)
    chance = HorizonChance(60, 57.6, 56.3, 1.3, confirmed=False)
    said = {
        name: chance_text(TimeSpan.LONG, chance, replace(check, pooled=pooled, failed=failed))
        for name, pooled, failed in (
            ("no better", bad, tuple(Criterion)),
            ("not whole", replace(bad, brier=0.24), (Criterion.POOLED_RANKING,)),
            ("untested", None, tuple(Criterion)),
            ("confirmed", replace(bad, brier=0.24), ()),
        )
    }
    start = (
        "A model fitted on past prices puts this at 57.6% for the next three months, against "
        "56.3% for any stock."
    )
    assert all(text.startswith(start) for text in said.values())
    assert said["no better"] == (
        f"{start} On later years this model was no better than the normal chance, so the "
        "difference means nothing so far."
    )
    assert "did not pass the whole check" in said["not whole"]
    assert "too short to test" in said["untested"]
    assert "the check confirms it" in said["confirmed"]
    assert "not a rating" in said["confirmed"]


def test_evidence_text(model: ChanceModel) -> None:
    short, medium, *others = (replace(check, failed=tuple(Criterion)) for check in model.checks)
    nothing = replace(model, checks=(short, medium, *others))
    assert evidence_text(nothing) == (
        f"{EVIDENCE_NOTE} The check on later years confirms it for no time span."
    )
    one = replace(model, checks=(short, replace(medium, failed=()), *others))
    assert evidence_text(one).endswith("confirms it only for these time spans: medium.")


def test_texts_of_the_check(model: ChanceModel, settings: Settings) -> None:
    assert span_text(TimeSpan.VERY_LONG, settings.chance) == "About a year: 252 trading days."
    assert set(SPAN_NAMES) == set(TimeSpan)
    for check in model.checks:
        sentence = check_text(check, settings.chance)
        assert sentence.startswith("Confirmed" if check.confirmed else "Not confirmed")
        assert ("larger than" in sentence) == (check.pooled.skill < 0)
        assert f"{rounded(100 * check.pooled.within_day_auc, 1):.1f}% of pairs" in sentence
        nothing = replace(check, years=(), pooled=None, failed=tuple(Criterion))
        assert "too short to test" in check_text(nothing, settings.chance)
        assert len(failed_texts(nothing, settings.chance)) == len(Criterion)
        assert "more than 51.0% of pairs" in " ".join(failed_texts(nothing, settings.chance))


def test_next_fit(model: ChanceModel) -> None:
    settings = module_settings()
    assert next_fit(model, settings) == FITTED + timedelta(days=30)
    assert "from 2017-10-10 on" in next_fit_text(model, settings, FITTED)
    assert "It is due" in next_fit_text(model, settings, FITTED + timedelta(days=30))
    other = tune(settings, "chance", ranges=3)
    assert "other settings" in next_fit_text(model, other, FITTED)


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
        again = store.add(model)
        assert [entry.id for entry in store.models("small")] == [again.id, 1]
        assert store.as_of_dates() == dict.fromkeys((1, 2, 3), model.as_of)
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
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 16
        assert connection.execute("SELECT DISTINCT chance FROM scan_results").fetchall() == [
            (None,)
        ]
    with closing(AppStore(path)) as store:
        assert store.latest_scan() == small_scan[0]
        assert store.stock_chance(1, "AAA") is None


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
        "plans short_term medium_term long_term",
        JobPhase.FITTING_CHANCE,
        "scan 2",
    ]
    assert first.notices == []
    before, after = recorder.scans
    assert [row.chance for row in before.rows] == [None] * 3
    chances = {row.ticker: row.chance for row in after.rows}
    assert chances["AAA"].horizons[0].chance > chances["BBB"].horizons[0].chance
    assert chances["BBB"].horizons == chances["CCC"].horizons
    assert [row.ticker for row in after.rows] == ["AAA", "BBB", "CCC"]
    with closing(AppStore(short.storage.app_db)) as store:
        assert store.latest_scan() == first.scan == after
        assert store.stock_chance(first.run_id, "AAA") == chances["AAA"]
        without = store.latest_scan(with_chances=False)
        assert without.rows == [replace(row, chance=None) for row in after.rows]
    with closing(HistoryStore(short.storage.app_db)) as store:
        [entry] = store.entries("AAA")
    logged = entry.chance
    assert (logged.model_id, logged.span) == (1, chances["AAA"].span)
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
    assert result.notices == [
        "The model of the chance of gain could not be fitted again: nothing to fit."
    ]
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
        assert chance.horizons[0].chance > chance.horizons[0].base
    # The text about AAA is the one from before, so only EXTRA has a new entry.
    with closing(HistoryStore(world.settings.storage.app_db)) as store:
        [entry] = store.entries("EXTRA")
    assert entry.source == LogSource.CHECK_ON_DEMAND
    assert entry.chance.horizons == chance.horizons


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
    assert len(rows) == 3
    answer = client.get("/api/stocks/aaa/chance").json()
    assert (answer["chance"], answer["empty"], answer["reasons"]) == (None, NO_MODEL_TEXT, [])
    assert client.get("/api/stocks/DDD/chance").status_code == 404


def test_api_with_a_model(client: TestClient, short: Settings, tmp_path: Path) -> None:
    result, _ = run(short, tmp_path)
    [stock] = [row for row in result.scan.rows if row.ticker == "AAA"]
    row = client.get("/api/scan/latest").json()["rows"][0]
    # The list says nothing about the chance.
    assert not [name for name in row if "chance" in name]
    assert set(row["ratings"]) == set(Strategy)
    answer = client.get("/api/stocks/AAA/chance").json()
    shown = answer["chance"]
    assert set(shown) == {"span", "span_name", "horizons"}
    assert shown["span_name"] == SPAN_NAMES[stock.chance.span]
    assert [entry["span"] for entry in shown["horizons"]] == list(TimeSpan)
    assert not any(entry["confirmed"] for entry in shown["horizons"])

    assert answer["empty"] is None
    assert answer["evidence"].startswith(EVIDENCE_NOTE)
    assert (answer["fitted_at"], answer["fitted_to"]) == ("2024-06-15T08:00:00Z", "2024-06-14")
    for entry, reasons in zip(stock.chance.horizons, answer["reasons"], strict=True):
        points = sum(item["points"] for item in reasons["contributions"])
        assert reasons["start"] + points == pytest.approx(entry.chance, abs=0.051)
        assert "too short to test" in reasons["check"]
        assert len(reasons["contributions"]) == len(feature_registry(short))

    overview = client.get("/api/chance").json()
    assert (overview["in_use"], overview["notes"]) == (True, CHANCE_NOTES)
    assert [entry["horizon"] for entry in overview["horizons"]] == [1, 2, 3, 5]
    assert overview["horizons"][0]["pooled"] is None
    assert len(overview["horizons"][0]["failed"]) == len(Criterion)
    assert overview["next_fit_at"] == "2024-07-15T08:00:00Z"
    assert [entry["id"] for entry in overview["fits"]["items"]] == [1]
    assert overview["fits"]["items"][0]["horizons"][0]["skill"] is None
    scoring = overview["scoring"]
    # The log has outcomes after 5, 20 and 60 sessions; here only 5 is a horizon of the chance.
    assert [entry["horizon"] for entry in scoring["horizons"]] == [5]
    assert (scoring["counts"]["logged"], scoring["counts"]["scored"]) == (3, 0)
    assert scoring["missing"]["due"] == "2024-06-24"
    assert "no outcome after 1 and 2 and 3 sessions" in scoring["notes"][0]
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
        assert shown["pooled"]["within_day_auc"] == check.pooled.within_day_auc
        assert [band["cases"] for band in shown["bands"]] == [band.cases for band in check.bands]
        assert sum(band["cases"] for band in shown["bands"]) == check.pooled.cases


def test_meta(client: TestClient, short: Settings) -> None:
    meta = client.get("/api/meta").json()
    assert meta["default_order"] == "best"
    assert [entry["id"] for entry in meta["strategies"]] == list(Strategy)
    assert EVIDENCE_NOTE in meta["chance"]["description"]
    assert [entry["id"] for entry in meta["chance"]["features"]] == list(feature_registry(short))
    assert [entry["horizon"] for entry in meta["chance"]["spans"]] == [1, 2, 3, 5]
    assert meta["chance"]["notes"] == CHANCE_NOTES
    figures = {entry["id"]: entry["name"] for entry in meta["chance"]["figures"]}
    assert figures.keys() <= ChanceJudgementOut.model_fields.keys()
    tail = f"{100 * short.chance.check.tail_share:.0f}%"
    assert (figures["top_share"], figures["bottom_share"]) == (
        f"Gains, highest {tail}",
        f"Gains, lowest {tail}",
    )
    assert str(short.backtest.min_cases) in meta["chance"]["too_few_cases"]["description"]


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
    assert "It is due" in output  # The run was in 2024.
    assert output.count("Not confirmed") == 4
    code, output = command("show", "--horizon", "2")
    assert code == 0
    assert "Medium: 2 sessions" in output
    assert "Short: 1 sessions" not in output
    assert "Breakout from a long low base, after 2 sessions" in output
    assert all(note in output for note in CHANCE_NOTES)
    code, output = command("show", "--horizon", "5")
    assert "Logged chances: 3. No outcome is known yet." in output
    assert "after the close of 2024-06-24." in output
    code, output = command("show", "--tickers", "aaa,DDD")
    assert code == 0
    assert EVIDENCE_NOTE in output
    assert "What moves the chance, the 5 largest, in points:" in output
    assert "Not rated in the latest scan." in output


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
