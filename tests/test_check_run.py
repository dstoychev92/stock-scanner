"""The check of a stock from end to end, with fakes for everything outside."""

import json
import threading
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest

from stock_scanner.analysis import Peers, analyse_stock
from stock_scanner.check import run as check_run
from stock_scanner.check.reaction import MissingFigure
from stock_scanner.check.result import CheckOrigin, CheckState
from stock_scanner.check.run import CheckError, ScanRunningError, check_stock, stored_check
from stock_scanner.check.texts import NO_SCAN_TEXT, SCAN_RUNNING_TEXT, SWITCHED_OFF_TEXT
from stock_scanner.company.overview import scan_quality
from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.company.provider import CompanyDataError, NewsGap
from stock_scanner.explain.provider import ModelRefusalError
from stock_scanner.explain.selection import make_explanation_model
from stock_scanner.history.entry import LogEntry, LogSource
from stock_scanner.history.fill import awaited_outcomes
from stock_scanner.history.status import history_status
from stock_scanner.history.texts import group_text
from stock_scanner.locks import CHECK_LOCK, PIPELINE_LOCK, file_lock
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.pipeline import run_pipeline
from stock_scanner.prices.provider import PriceProviderError, Quote
from stock_scanner.prices.store import PriceStore
from stock_scanner.quality import QualityForScan
from stock_scanner.scan import rate_stocks
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.check_store import CheckStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.profile_store import ProfileStore, StoredProfile
from stock_scanner.universe import preset_members
from tests.check_helpers import (
    FRIDAY_EVENING,
    GOOD_CHECK,
    MONDAY_EVENING,
    STORY,
    THURSDAY,
    CheckWorld,
    story,
)
from tests.company_helpers import MAKER, FakeProfileProvider
from tests.explain_helpers import USAGE, FakeModel
from tests.helpers import FRIDAY, FakeProvider, tune

HOUR = timedelta(hours=1)


def logged(world: CheckWorld, ticker: str = "AAA") -> list[LogEntry]:
    """The log entries of checks, not those of the scan."""
    with closing(HistoryStore(world.settings.storage.app_db)) as store:
        entries = store.entries(ticker)
    return [entry for entry in entries if entry.source == LogSource.CHECK_ON_DEMAND]


def test_a_check_is_written_stored_and_logged(world: CheckWorld) -> None:
    world.costs = True
    result = world.check("aaa")
    assert (result.state, result.origin) == (CheckState.WRITTEN, CheckOrigin.NEW)
    assert result.written_at == FRIDAY_EVENING

    check = result.check
    assert (check.ticker, check.name, check.as_of) == ("AAA", "Alpha", FRIDAY)
    assert (check.scan_date, check.backtest_as_of) == (FRIDAY, FRIDAY)
    [reaction] = check.reactions
    assert (reaction.session, reaction.news_ids) == (THURSDAY, ["N1"])
    # AAA and the benchmark have the same closes, one more each session.
    close = check.close
    assert reaction.first_day.stock == pytest.approx((close - 1) / (close - 2) - 1)
    assert reaction.first_day.difference == pytest.approx(0)
    assert reaction.following.missing == MissingFigure.NOT_FINISHED
    assert reaction.volume_ratio == pytest.approx(1)

    answer = result.answer
    assert answer is not None
    [topic] = answer.parts.what_happened
    assert topic.sources[0].link == "https://news/1"
    assert answer.parts.price_reaction[0].sessions == [THURSDAY]
    assert answer.explanation.news_adjustment.points == -10

    # It is stored as it was returned, and costs what the tokens cost.
    assert stored_check("AAA", world.settings) == replace(result, origin=CheckOrigin.CACHED)
    with closing(CheckStore(world.settings.storage.app_db)) as store:
        assert store.cost_of_day(FRIDAY) == pytest.approx(0.5)

    [entry] = logged(world)
    assert (entry.scan_date, entry.run_id, entry.top_group) == (FRIDAY, None, False)
    assert group_text(entry) == "checked on demand"
    assert entry.explanation is not None
    assert entry.explanation.content == answer.explanation
    # The history is too short for past cases over 60 sessions.
    assert [rate.horizon for rate in entry.explanation.base_rates] == [5, 20]
    assert entry.check is not None
    assert entry.check.parts == answer.parts
    assert entry.check.reactions == (reaction,)
    assert entry.adjustment == -10
    assert [headline.id for headline in entry.headlines] == ["N1"]
    assert entry.market_score == check.market_score


def test_what_the_model_is_given(world: CheckWorld) -> None:
    world.with_quotes(AAA=Quote(987.65, FRIDAY_EVENING))
    world.check()
    [request] = world.model.requests
    document = json.loads(request.document)
    assert document["check"] == {
        "as_of": "2024-06-14",
        "market_conditions_as_of": "2024-06-14",
        "company_figures_downloaded_on": "2024-06-14",
        "news_days": 14,
        "news_items_left_out": 0,
        "news_incomplete_days": [],
        "news_complete_from": None,
    }
    [session] = document["reactions"]["news_sessions"]
    assert (session["session"], session["news_ids"]) == ("2024-06-13", ["N1"])
    assert session["first_day"]["from_close_of"] == "2024-06-12"
    assert session["first_day"]["difference_points"] == 0
    assert session["following"]["stock_percent"] is None
    assert session["following"]["missing"] == "not known yet"
    assert session["volume_ratio"] == 1
    assert [item["id"] for item in document["news"]] == ["N1"]
    # The scan of the same date was logged, but it is not an earlier entry.
    assert document["history"] == []
    # Neither the latest price nor the time of the check.
    assert "987.65" not in request.document
    assert "22:00" not in request.document


def test_a_check_rates_like_the_scan_of_the_same_date(world: CheckWorld) -> None:
    with closing(AppStore(world.settings.storage.app_db)) as store:
        scan = store.latest_scan()
    assert scan is not None
    [row] = [row for row in scan.rows if row.ticker == "AAA"]
    rated = world.check().check.rated
    assert rated is not None
    assert rated.signals == row.signals
    assert rated.group_scores == row.group_scores
    for strategy, rating in row.ratings.items():
        assert rated.ratings[strategy].signs == rating.signs
        assert rated.ratings[strategy].rating == rating.rating
    assert rated.best_strategy == row.best_strategy
    assert rated.quality == row.quality.quality.rating


def test_every_stock_ranks_as_in_the_whole_market(world: CheckWorld) -> None:
    settings = world.settings
    with closing(AppStore(settings.storage.app_db)) as store:
        scan = store.latest_scan()
    assert scan is not None
    members = preset_members(settings.universe, "small", world.folder).set_index("ticker")
    with closing(PriceStore(settings.storage.price_db)) as prices:
        bars = prices.load_many(list(members.index))
        benchmark = prices.load_bars("SPY")
    for row in scan.rows:
        analysis = analyse_stock(
            row.ticker,
            bars[row.ticker],
            benchmark,
            Peers(bars, settings),
            settings,
            members=members.loc[[row.ticker]],
            preset="small",
            peers_on=FRIDAY,
        )
        [[alone], excluded] = rate_stocks(analysis, settings)
        assert excluded == []
        assert (alone.signals, alone.details) == (row.signals, row.details)
        for strategy, rating in row.ratings.items():
            assert alone.ratings[strategy].signs_change == rating.signs_change


def test_a_recent_check_is_used_again(world: CheckWorld) -> None:
    first = world.check()
    requests = len(world.prices.requests), len(world.company.requests)
    again = world.check(now=FRIDAY_EVENING + 3.9 * HOUR)
    assert again == replace(first, origin=CheckOrigin.CACHED)
    assert (len(world.prices.requests), len(world.company.requests)) == requests
    assert len(world.model.requests) == 1

    # After the cache time the data is downloaded, but it still says the same.
    later = world.check(now=FRIDAY_EVENING + 4 * HOUR)
    assert later.origin == CheckOrigin.UNCHANGED
    assert len(world.company.requests) > requests[1]
    assert len(world.model.requests) == 1


def test_a_new_session_needs_a_new_check(world: CheckWorld) -> None:
    settings = tune(world.settings, "check", cache_hours=1000)
    world.settings = settings
    world.check()
    monday = world.check(now=MONDAY_EVENING)
    assert (monday.origin, monday.check.as_of) == (CheckOrigin.NEW, date(2024, 6, 17))
    # What concerns the whole market is still from the scan.
    assert monday.check.scan_date == FRIDAY
    assert len(world.model.requests) == 2
    document = json.loads(world.model.requests[1].document)
    assert document["check"]["market_conditions_as_of"] == "2024-06-14"
    # The entries of the earlier scan date are part of the input.
    assert {past["scan_date"] for past in document["history"]} == {"2024-06-14"}
    assert [entry.scan_date for entry in logged(world)] == [date(2024, 6, 17), FRIDAY]


def test_refresh_without_news_asks_no_model(world: CheckWorld) -> None:
    first = world.check()
    world.with_quotes(AAA=Quote(500.0, FRIDAY_EVENING))
    again = world.check(now=FRIDAY_EVENING + HOUR, refresh=True)
    assert (again.state, again.origin) == (CheckState.WRITTEN, CheckOrigin.UNCHANGED)
    assert again.answer == first.answer
    assert again.written_at == FRIDAY_EVENING
    assert again.check.checked_at == FRIDAY_EVENING + HOUR
    assert again.check.quote is not None
    assert len(world.model.requests) == 1
    assert len(logged(world)) == 1


def test_refresh_with_news_writes_again(world: CheckWorld) -> None:
    world.check()
    world.with_news(AAA=[STORY, story(2, "2024-06-14 21:00")])
    again = world.check(now=FRIDAY_EVENING + HOUR, refresh=True)
    assert (again.state, again.origin) == (CheckState.WRITTEN, CheckOrigin.NEW)
    assert again.written_at == FRIDAY_EVENING + HOUR
    assert len(world.model.requests) == 2
    # An item from after the close belongs to the Monday, of which nothing is known yet.
    monday, thursday = again.check.reactions
    assert (monday.session, monday.news_ids) == (date(2024, 6, 17), ["N1"])
    assert monday.first_day.missing == MissingFigure.NOT_FINISHED
    assert (thursday.session, thursday.news_ids) == (THURSDAY, ["N2"])
    assert len(logged(world)) == 2


def test_the_cost_limit(world: CheckWorld) -> None:
    world.costs = True
    world.settings = tune(world.settings, "check", max_cost_per_day_usd=0.4)
    world.check()
    world.with_news(AAA=[story(5, "2024-06-13 13:00")])
    result = world.check(now=FRIDAY_EVENING + HOUR, refresh=True)
    assert (result.state, result.answer) == (CheckState.NOT_WRITTEN, None)
    assert "today's checks have cost 0.5000 USD" in result.problem
    assert len(result.check.reactions) == 1
    assert len(world.model.requests) == 1
    # Nothing came of it, so the earlier check is still the stored one.
    assert stored_check("AAA", world.settings).answer is not None
    # The next day (UTC) has its own limit.
    tomorrow = world.check(now=FRIDAY_EVENING + 3 * HOUR, refresh=True)
    assert tomorrow.state == CheckState.WRITTEN


def test_failed_tries_cost_too_and_are_not_used_again(world: CheckWorld) -> None:
    world.costs = True
    world.model = FakeModel([ModelRefusalError("declined", USAGE)], good=GOOD_CHECK)
    failed = world.check()
    assert (failed.state, failed.answer) == (CheckState.FAILED, None)
    assert failed.problem == "Nothing could be written: declined."
    assert failed.author.provider == "anthropic"
    assert logged(world) == []
    assert stored_check("AAA", world.settings).state == CheckState.FAILED
    with closing(CheckStore(world.settings.storage.app_db)) as store:
        assert store.cost_of_day(FRIDAY) == pytest.approx(0.5)
    assert world.check().state == CheckState.WRITTEN


def test_an_unusable_answer_is_asked_for_again(world: CheckWorld) -> None:
    broken = {**GOOD_CHECK, "price_reaction": [{"text": "Up.", "sessions": ["2024-06-12"]}]}
    world.model = FakeModel([broken], good=GOOD_CHECK)
    assert world.check().state == CheckState.WRITTEN
    assert len(world.model.requests) == 2


def test_an_unknown_ticker(world: CheckWorld) -> None:
    with pytest.raises(CheckError, match="There are no prices for NOPE. Check the ticker."):
        world.check("nope")
    with pytest.raises(CheckError, match="Give the ticker"):
        world.check(" ")
    assert world.model.requests == []


def test_a_stock_that_fails_the_filters(world: CheckWorld) -> None:
    result = world.check("DDD")
    assert (result.state, result.origin) == (CheckState.UNRATED, CheckOrigin.NEW)
    assert (result.answer, result.problem, result.check.rated) == (None, None, None)
    assert len(result.check.not_rated_because) == 1
    assert [reaction.session for reaction in result.check.reactions] == [THURSDAY]
    assert result.check.reactions[0].first_day.stock == 0
    assert world.model.requests == []
    assert logged(world, "DDD") == []
    # It is stored and used again like any other.
    assert world.check("DDD").origin == CheckOrigin.CACHED


def test_a_stock_without_recent_prices(world: CheckWorld) -> None:
    halted = world.prices.bars["AAA"]
    world.prices.bars["AAA"] = halted[halted.index <= pd.Timestamp(FRIDAY)]
    result = world.check(now=datetime(2024, 7, 1, 22, 0, tzinfo=UTC))
    assert result.state == CheckState.UNRATED
    assert result.check.not_rated_because == [
        "The newest price is from 2024-06-14, which is too old"
    ]


def test_a_ticker_outside_the_preset(world: CheckWorld) -> None:
    result = world.check("EXTRA")
    # No news, so the prepared answer cites an item that does not exist.
    assert result.state == CheckState.FAILED
    # Its name and sector are those of its company profile.
    assert (result.check.name, result.check.sector) == ("Maker Corporation", "Industrials")
    assert result.check.rated is not None
    assert result.check.rated.quality is not None
    assert result.check.reactions == []


def test_the_profile_of_the_checked_stock_is_downloaded(world: CheckWorld) -> None:
    world.company = None  # It needs no key.
    world.check()
    assert world.profiles.requests == [("AAA", False)]
    with closing(ProfileStore(world.settings.storage.app_db)) as store:
        stored = store.newest("AAA")
    assert stored == StoredProfile("AAA", FRIDAY_EVENING, MAKER)
    # A stock of a member list keeps the name and the sector of the list.
    check = world.check(now=FRIDAY_EVENING + HOUR, refresh=True).check
    assert (check.name, check.sector) == ("Alpha", "Tech")
    assert len(world.profiles.requests) == 1
    world.check(now=FRIDAY_EVENING + timedelta(days=7), refresh=True)
    assert len(world.profiles.requests) == 2


@pytest.mark.parametrize(
    ("profile", "expected"),
    [
        (None, ("EXTRA", "Unknown")),
        (CompanyProfile(name="Extra Inc."), ("Extra Inc.", "Unknown")),
        (CompanyProfile(sector="Tech"), ("EXTRA", "Tech")),
    ],
)
def test_a_missing_name_or_sector_outside_the_lists(
    world: CheckWorld, profile: CompanyProfile | None, expected: tuple[str, str]
) -> None:
    profiles = {} if profile is None else {"EXTRA": profile}
    world.profiles = FakeProfileProvider(profiles, strict=True)
    check = world.check("EXTRA").check
    assert (check.name, check.sector) == expected
    notice = "The company profile could not be downloaded. Reason: nothing known."
    assert (notice in check.notices) == (profile is None)


def test_the_sector_of_a_profile_does_not_change_the_quality_ranking(
    world: CheckWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    sectors = []

    def spy(store: object, ranked_in: dict[str, str], *rest: object) -> QualityForScan:
        sectors.append(ranked_in)
        return scan_quality(store, ranked_in, *rest)

    monkeypatch.setattr(check_run, "scan_quality", spy)
    # The sector of the preset's own stocks.
    world.profiles = FakeProfileProvider({"EXTRA": CompanyProfile(sector="Tech")})
    world.check("EXTRA")
    [ranked_in] = sectors
    assert (ranked_in["AAA"], ranked_in["EXTRA"]) == ("Tech", "Unknown")


def test_without_a_finnhub_key(world: CheckWorld) -> None:
    world.company = None
    result = world.check()
    assert result.check.news_downloaded is False
    assert any("FINNHUB_API_KEY is not set" in notice for notice in result.check.notices)
    assert result.check.reactions == []


def test_failed_company_downloads_are_notices(world: CheckWorld) -> None:
    world.check()
    assert world.company is not None
    world.company = replace(
        world.company, failures={"AAA": [CompanyDataError("down"), CompanyDataError("down")]}
    )
    result = world.check(now=FRIDAY_EVENING + HOUR, refresh=True)
    assert result.state == CheckState.WRITTEN
    assert result.check.news_downloaded is False
    # What was stored before is still used.
    assert len(result.check.news) == 1
    assert any("may be missing or out of date. Reason: down." in n for n in result.check.notices)


def test_a_gap_in_the_news_is_a_notice_and_part_of_the_input(world: CheckWorld) -> None:
    assert world.company is not None
    gap = NewsGap((FRIDAY,), STORY.published_at, "the source cuts long answers off")
    world.company = replace(world.company, gaps={"AAA": gap})
    result = world.check()
    assert result.state == CheckState.WRITTEN
    assert result.check.news_downloaded
    assert (
        "Some news of 2024-06-14 may be missing: the source cuts off its answer for a day with a "
        "lot of news. News before 2024-06-13 12:00 UTC is missing or incomplete: the source cuts "
        "long answers off."
    ) in result.check.notices
    document = json.loads(world.model.requests[0].document)
    assert document["check"]["news_incomplete_days"] == ["2024-06-14"]
    assert document["check"]["news_complete_from"] == "2024-06-13T12:00:00+00:00"


def test_a_failed_price_download_uses_the_stored_prices(world: CheckWorld) -> None:
    world.prices = FakeProvider(
        world.prices.bars, failures=[PriceProviderError("down") for _ in range(9)]
    )
    result = world.check(now=MONDAY_EVENING)
    assert result.check.as_of == FRIDAY
    assert any("could not be updated" in notice for notice in result.check.notices)


def test_the_quote_is_shown_only(world: CheckWorld) -> None:
    failed = world.check()
    assert failed.check.quote is None
    assert failed.check.notices == ["The latest price could not be downloaded. Reason: no quote."]
    close = failed.check.close

    # From the session of the close: it says nothing new.
    world.with_quotes(AAA=Quote(close, datetime(2024, 6, 14, 20, 0, tzinfo=UTC)))
    same = world.check(refresh=True)
    assert same.check.quote is not None
    assert same.check.quote.change is None

    # During the session of the Monday.
    monday = datetime(2024, 6, 17, 15, 0, tzinfo=UTC)
    world.with_quotes(AAA=Quote(close * 1.05, monday))
    later = world.check(now=monday, refresh=True)
    assert later.check.as_of == FRIDAY
    assert later.check.quote is not None
    assert later.check.quote.change == pytest.approx(0.05)
    with closing(PriceStore(world.settings.storage.price_db)) as store:
        assert store.load_bars("AAA").index[-1] == pd.Timestamp(FRIDAY)


def test_without_a_stored_scan(world: CheckWorld) -> None:
    world.settings.storage.app_db.unlink()
    with pytest.raises(CheckError, match="Run a scan first") as error:
        world.check()
    assert str(error.value) == NO_SCAN_TEXT
    # It stops before any download.
    assert world.prices.requests == []


def test_switched_off(world: CheckWorld) -> None:
    result = check_stock(
        "AAA",
        world.settings,
        replace(world.sources(), model=lambda _: None),
        now=lambda: FRIDAY_EVENING,
        directory=world.folder,
    )
    assert (result.state, result.problem) == (CheckState.NOT_WRITTEN, SWITCHED_OFF_TEXT)
    assert stored_check("AAA", world.settings) is None


def test_a_sample_does_not_stand_in_for_a_model(world: CheckWorld) -> None:
    def check(sources: check_run.CheckSources) -> CheckOrigin:
        return check_stock(
            "AAA",
            world.settings,
            sources,
            now=lambda: FRIDAY_EVENING,
            directory=world.folder,
        ).origin

    sample = replace(world.sources(), model=make_explanation_model)
    assert check(sample) == CheckOrigin.NEW
    assert check(sample) == CheckOrigin.CACHED
    assert check(world.sources()) == CheckOrigin.NEW


def test_no_check_while_the_pipeline_runs(world: CheckWorld) -> None:
    first = world.check()
    lock = world.settings.storage.lock_dir / PIPELINE_LOCK
    with file_lock(lock, shared=True):
        with pytest.raises(ScanRunningError) as error:
            world.check(refresh=True)
        assert str(error.value) == SCAN_RUNNING_TEXT
        # What is stored can be shown all the same.
        assert world.check() == replace(first, origin=CheckOrigin.CACHED)
    assert world.check(refresh=True).origin == CheckOrigin.UNCHANGED


def test_two_checks_at_once_write_one_answer(world: CheckWorld) -> None:
    origins: list[CheckOrigin] = []
    threads = [
        threading.Thread(target=lambda: origins.append(world.check().origin)) for _ in range(2)
    ]
    # Both wait for this lock, so neither can finish before the other has started.
    with file_lock(world.settings.storage.lock_dir / CHECK_LOCK):
        for thread in threads:
            thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert sorted(origins) == [CheckOrigin.CACHED, CheckOrigin.NEW]
    assert len(world.model.requests) == 1
    assert len(logged(world)) == 1


def test_a_failed_log_is_a_notice(world: CheckWorld, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(HistoryStore, "add_entries", fail)
    result = world.check()
    assert result.state == CheckState.WRITTEN
    assert "disk full" in result.check.notices[-1]


def test_outcomes_of_a_checked_stock(world: CheckWorld) -> None:
    """The next run downloads its prices, although it is not in the preset, and scores it."""
    settings = world.settings
    world.with_news(EXTRA=[STORY])
    assert world.check("EXTRA").state == CheckState.WRITTEN
    calendar = MarketCalendar(settings.market)
    with closing(HistoryStore(settings.storage.app_db)) as store:
        awaited = awaited_outcomes(store, settings, calendar)
        assert {entry.horizon for entry in awaited if entry.ticker == "EXTRA"} == {5, 20, 60}

    # Five sessions after the Friday, with a holiday between.
    end = date(2024, 6, 24)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(MarketCalendar, "latest_closed_session", lambda self: end)
        run_pipeline(settings, world.prices, directory=world.folder)
    with closing(HistoryStore(settings.storage.app_db)) as store:
        [outcome] = store.outcomes("EXTRA")
        # A check does not make a stock one that the daily run follows.
        [entry] = store.entries("EXTRA")
    assert (outcome.horizon, outcome.target_date) == (5, end)
    assert outcome.return_percent == pytest.approx(100 * ((entry.close + 5) / entry.close - 1))


def test_a_check_leaves_the_status_of_the_daily_run_alone(world: CheckWorld) -> None:
    def status() -> tuple[date | None, int]:
        with closing(HistoryStore(world.settings.storage.app_db)) as store:
            newest = history_status(store, world.settings, MarketCalendar(world.settings.market))
        return newest.scan_date, newest.top

    before = status()
    world.check(now=MONDAY_EVENING)
    assert status() == before
