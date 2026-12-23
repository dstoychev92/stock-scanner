"""Update rules. Sessions run from Monday 2024-06-10 to Friday 2024-06-14."""

import logging
from collections.abc import Callable, Sequence
from datetime import date

import pandas as pd
import pytest

from stock_scanner.config import PriceSettings, Settings
from stock_scanner.prices.provider import PriceBatch, PriceProviderError
from stock_scanner.prices.store import PriceStore
from stock_scanner.prices.updater import UpdateReport, update_prices
from tests.helpers import FakeProvider, Request, make_bars, weekdays_between

WEDNESDAY = date(2024, 6, 12)
FRIDAY = date(2024, 6, 14)
JUNE_24 = date(2024, 6, 24)
FULL_START = date(2014, 6, 12)  # ten years before Wednesday
CLOSES = {
    "2024-06-10": 100.0,
    "2024-06-11": 101.0,
    "2024-06-12": 102.0,
    "2024-06-13": 103.0,
    "2024-06-14": 104.0,
}

Update = Callable[..., UpdateReport]


@pytest.fixture
def prices(settings: Settings) -> PriceSettings:
    retry = settings.prices.retry.model_copy(
        update={
            "max_attempts": 3,
            "base_delay_seconds": 5.0,
            "multiplier": 3.0,
            "max_delay_seconds": 100.0,
            "max_consecutive_failed_batches": 2,
            "single_attempt_after_failures": 2,
        }
    )
    return settings.prices.model_copy(
        update={
            "retry": retry,
            "batch_size": 2,
            "batch_delay_seconds": 1.0,
            "history_years": 10,
            "gap_grace_sessions": 3,
            "history_shrink_tolerance_days": 10,
        }
    )


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def update(store: PriceStore, prices: PriceSettings, sleeps: list[float]) -> Update:
    def run(
        provider: FakeProvider, tickers: list[str], target: date, **changes: object
    ) -> UpdateReport:
        settings = prices.model_copy(update=changes)
        return update_prices(
            tickers,
            provider,
            store,
            settings,
            target,
            sessions_between=weekdays_between,
            sleep=sleeps.append,
        )

    return run


def closes(store: PriceStore, ticker: str) -> list[float]:
    return store.load_bars(ticker)["close"].tolist()


def test_first_run_downloads_full_history(update: Update, store: PriceStore) -> None:
    provider = FakeProvider({name: make_bars(CLOSES) for name in "ABC"})
    report = update(provider, ["A", "B", "C", "A"], WEDNESDAY)
    assert provider.requests == [
        Request(("A", "B"), FULL_START, WEDNESDAY),
        Request(("C",), FULL_START, WEDNESDAY),
    ]
    assert closes(store, "C") == [100, 101, 102]
    assert (report.requested, report.updated, report.rows_written) == (3, 3, 9)
    assert store.statuses()["A"].history_start_requested == FULL_START


def test_second_run_makes_no_request(update: Update) -> None:
    provider = FakeProvider({"A": make_bars(CLOSES), "B": make_bars(CLOSES)})
    update(provider, ["A", "B"], WEDNESDAY)
    provider.requests.clear()
    report = update(provider, ["A", "B"], WEDNESDAY)
    assert provider.requests == []
    assert (report.up_to_date, report.updated, report.rows_written) == (2, 0, 0)
    assert report.provider_requests == 0


def test_new_sessions_only(update: Update, store: PriceStore) -> None:
    provider = FakeProvider({"A": make_bars(CLOSES), "B": make_bars(CLOSES)})
    update(provider, ["A"], date(2024, 6, 11))
    update(provider, ["B"], WEDNESDAY)
    # A change in an old row that the overlap does not cover shows whether the
    # cached row was left alone.
    provider.bars["A"].loc["2024-06-10", "close"] = 1.0
    provider.requests.clear()

    report = update(provider, ["A", "B"], FRIDAY)
    assert provider.requests == [
        Request(("A",), date(2024, 6, 11), FRIDAY),
        Request(("B",), WEDNESDAY, FRIDAY),
    ]
    assert closes(store, "A") == [100, 101, 102, 103, 104]
    assert closes(store, "B") == [100, 101, 102, 103, 104]
    assert (report.updated, report.refetched) == (2, 0)


@pytest.mark.parametrize(
    "action", [{"split_ratio": {"2024-06-13": 2.0}}, {"dividend": {"2024-06-13": 0.5}}]
)
def test_new_action_replaces_the_history(
    update: Update, store: PriceStore, action: dict[str, dict[str, float]]
) -> None:
    update(FakeProvider({"A": make_bars(CLOSES)}), ["A"], WEDNESDAY)
    # The overlapping session is unchanged: the action alone must trigger it.
    adjusted = make_bars(CLOSES | {"2024-06-10": 50.0}, **action)
    provider = FakeProvider({"A": adjusted})
    report = update(provider, ["A"], FRIDAY)
    assert provider.requests == [
        Request(("A",), WEDNESDAY, FRIDAY),
        Request(("A",), date(2014, 6, 14), FRIDAY),
    ]
    assert closes(store, "A") == [50, 101, 102, 103, 104]
    [(column, values)] = action.items()
    assert store.load_bars("A").loc["2024-06-13", column] == values["2024-06-13"]
    assert (report.updated, report.refetched) == (0, 1)


@pytest.mark.parametrize("column", ["close", "adj_close"])
def test_changed_overlap_replaces_the_history(
    update: Update, store: PriceStore, column: str
) -> None:
    update(FakeProvider({"A": make_bars(CLOSES)}), ["A"], WEDNESDAY)
    revised = make_bars(CLOSES, **{column: {"2024-06-10": 99.0, "2024-06-12": 101.0}})
    report = update(FakeProvider({"A": revised}), ["A"], FRIDAY)
    assert report.refetched == 1
    assert store.load_bars("A")[column].tolist() == [99, 101, 101, 103, 104]


def test_action_reported_late_replaces_the_history(update: Update, store: PriceStore) -> None:
    update(FakeProvider({"A": make_bars(CLOSES)}), ["A"], WEDNESDAY)
    # A dividend adjusts only the days before it, so the overlap price is the same.
    late = make_bars(
        CLOSES, dividend={"2024-06-12": 1.0}, adj_close={"2024-06-10": 99.0, "2024-06-11": 100.0}
    )
    report = update(FakeProvider({"A": late}), ["A"], FRIDAY)
    assert report.refetched == 1
    assert store.load_bars("A")["adj_close"].tolist() == [99, 100, 102, 103, 104]


def test_overlap_missing_from_the_new_data_replaces_the_history(
    update: Update, store: PriceStore
) -> None:
    update(FakeProvider({"A": make_bars(CLOSES)}), ["A"], WEDNESDAY)
    without = make_bars(CLOSES).drop(pd.Timestamp("2024-06-12"))
    assert update(FakeProvider({"A": without}), ["A"], FRIDAY).refetched == 1
    assert closes(store, "A") == [100, 101, 103, 104]


def test_small_revision_of_the_overlap_updates_one_row(update: Update, store: PriceStore) -> None:
    update(FakeProvider({"A": make_bars(CLOSES)}), ["A"], WEDNESDAY)
    revised = make_bars(
        CLOSES,
        volume={"2024-06-10": 5.0, "2024-06-12": 2000.0},
        close={"2024-06-12": 102.001},  # a relative change of 0.00001
    )
    provider = FakeProvider({"A": revised})
    report = update(provider, ["A"], FRIDAY)
    assert len(provider.requests) == 1
    assert (report.updated, report.refetched, report.rows_written) == (1, 0, 3)
    assert store.load_bars("A")["volume"].tolist() == [1000, 1000, 2000, 1000, 1000]


def test_deeper_history_setting_triggers_a_backfill(update: Update, store: PriceStore) -> None:
    long = {"2016-06-10": 50.0} | CLOSES
    provider = FakeProvider({"A": make_bars(long)})
    update(provider, ["A"], WEDNESDAY, history_years=5)
    assert len(closes(store, "A")) == 3
    provider.requests.clear()

    report = update(provider, ["A"], WEDNESDAY, history_years=10)
    assert provider.requests == [Request(("A",), FULL_START, WEDNESDAY)]
    assert closes(store, "A") == [50, 100, 101, 102]
    assert report.refetched == 1

    provider.requests.clear()
    update(provider, ["A"], WEDNESDAY, history_years=5)
    assert provider.requests == []
    assert len(closes(store, "A")) == 4


def test_bars_after_the_target_are_not_stored(update: Update, store: PriceStore) -> None:
    provider = FakeProvider({"A": make_bars(CLOSES)}, ignores_end=True)
    update(provider, ["A"], WEDNESDAY)
    assert closes(store, "A") == [100, 101, 102]
    update(provider, ["A"], date(2024, 6, 13))
    assert closes(store, "A") == [100, 101, 102, 103]


def test_failed_batch_is_retried_with_backoff(
    update: Update, store: PriceStore, sleeps: list[float]
) -> None:
    limited = PriceProviderError("rate limited")
    provider = FakeProvider(
        {name: make_bars(CLOSES) for name in "ABC"}, failures=[limited, limited]
    )
    report = update(provider, ["A", "B", "C"], WEDNESDAY)
    # Two backoff delays for the first batch, then the pause before the second.
    assert sleeps == [5, 15, 1]
    assert [request.tickers for request in provider.requests] == [("A", "B")] * 3 + [("C",)]
    assert report.failed == {}
    assert closes(store, "A") == [100, 101, 102]


def test_batch_that_keeps_failing_does_not_stop_the_run(update: Update, store: PriceStore) -> None:
    down = [PriceProviderError("network down")] * 3
    provider = FakeProvider({name: make_bars(CLOSES) for name in "ABC"}, failures=down)
    report = update(provider, ["A", "B", "C"], WEDNESDAY)
    assert report.failed == {"A": "network down", "B": "network down"}
    assert closes(store, "C") == [100, 101, 102]


def test_missing_ticker_is_recorded_as_failed(
    update: Update, store: PriceStore, caplog: pytest.LogCaptureFixture
) -> None:
    provider = FakeProvider({"A": make_bars(CLOSES), "OLD": make_bars(CLOSES)})
    update(provider, ["OLD"], WEDNESDAY)
    del provider.bars["OLD"]
    provider.requests.clear()

    with caplog.at_level(logging.ERROR):
        report = update(provider, ["A", "NOPE", "OLD"], FRIDAY)
    assert report.failed == {"NOPE": "not found", "OLD": "not found"}
    assert {record.message.split(":")[0] for record in caplog.records} == {"NOPE", "OLD"}
    assert closes(store, "A") == [100, 101, 102, 103, 104]
    assert closes(store, "OLD") == [100, 101, 102]
    assert sum("NOPE" in request.tickers for request in provider.requests) == 3
    assert sum("A" in request.tickers for request in provider.requests) == 1

    update(provider, ["NOPE"], FRIDAY)
    status = store.statuses()["NOPE"]
    assert (status.last_error, status.consecutive_failures) == ("not found", 2)
    assert (status.last_date, status.last_success_at) == (None, None)


def test_ticker_that_left_the_universe_is_untouched(update: Update, store: PriceStore) -> None:
    provider = FakeProvider({"A": make_bars(CLOSES), "GONE": make_bars(CLOSES)})
    update(provider, ["A", "GONE"], WEDNESDAY)
    before = store.statuses()["GONE"]
    update(provider, ["A"], FRIDAY)
    assert closes(store, "GONE") == [100, 101, 102]
    assert store.statuses()["GONE"] == before


def test_session_not_published_yet_is_reported(update: Update, store: PriceStore) -> None:
    provider = FakeProvider({"A": make_bars(CLOSES)})
    update(provider, ["A"], FRIDAY)
    report = update(provider, ["A"], date(2024, 6, 17))
    assert report.behind == {"A": FRIDAY}
    assert report.at_target_session == 0
    assert store.runs().iloc[-1]["tickers_behind"] == 1
    assert report.failed == {}
    # The next run asks again and picks the session up.
    provider.bars["A"] = make_bars(CLOSES | {"2024-06-17": 105.0})
    assert update(provider, ["A"], date(2024, 6, 17)).behind == {}
    assert closes(store, "A")[-1] == 105


def test_every_run_is_recorded_with_its_counts(update: Update, store: PriceStore) -> None:
    provider = FakeProvider({name: make_bars(CLOSES) for name in ("A", "B", "C")})
    update(provider, ["A", "B"], WEDNESDAY)
    update(provider, ["C"], FRIDAY)
    provider.bars["B"] = make_bars(CLOSES, dividend={"2024-06-13": 1.0})
    update(provider, ["A", "B", "C", "NOPE"], FRIDAY)

    runs = store.runs()
    assert len(runs) == 3
    last = runs.iloc[-1]
    assert last["target_session"] == "2024-06-14"
    assert last["finished_at"] >= last["started_at"]
    counts = ["requested", "up_to_date", "updated", "refetched", "failed"]
    assert [last[f"tickers_{name}"] for name in counts] == [4, 1, 1, 1, 1]
    assert [last["tickers_behind"], last["tickers_not_attempted"], last["aborted"]] == [0, 0, 0]
    assert last["rows_written"] == 3 + 5  # A from the overlap on, B in full


def test_progress_reaches_the_total(store: PriceStore, prices: PriceSettings) -> None:
    provider = FakeProvider({name: make_bars(CLOSES) for name in "ABC"})
    seen: list[tuple[int, int]] = []
    update_prices(
        ["A", "B", "C"],
        provider,
        store,
        prices,
        WEDNESDAY,
        sessions_between=weekdays_between,
        sleep=lambda _: None,
        on_progress=lambda done, total: seen.append((done, total)),
    )
    assert seen == [(2, 3), (3, 3)]


# Gaps: the grace window is three sessions, so on Friday it starts on Wednesday.


def without(day: str) -> pd.DataFrame:
    return make_bars({key: value for key, value in CLOSES.items() if key != day})


def test_recent_gap_stops_the_increment_until_it_is_filled(
    update: Update, store: PriceStore
) -> None:
    provider = FakeProvider({"A": without("2024-06-13")})
    update(provider, ["A"], WEDNESDAY)
    report = update(provider, ["A"], FRIDAY)
    assert closes(store, "A") == [100, 101, 102]
    assert report.behind == {"A": WEDNESDAY}

    provider.bars["A"] = make_bars(CLOSES)
    provider.requests.clear()
    report = update(provider, ["A"], FRIDAY)
    assert provider.requests == [Request(("A",), WEDNESDAY, FRIDAY)]
    assert closes(store, "A") == [100, 101, 102, 103, 104]
    assert report.behind == {}


def test_recent_gap_truncates_a_full_download(update: Update, store: PriceStore) -> None:
    report = update(FakeProvider({"A": without("2024-06-12")}), ["A"], FRIDAY)
    assert closes(store, "A") == [100, 101]
    assert report.behind == {"A": date(2024, 6, 11)}


def test_old_gap_is_accepted_with_a_warning(
    update: Update, store: PriceStore, caplog: pytest.LogCaptureFixture
) -> None:
    provider = FakeProvider({"A": without("2024-06-11")})
    report = update(provider, ["A"], FRIDAY)
    assert closes(store, "A") == [100, 102, 103, 104]
    assert report.behind == {}
    [warning] = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert warning.startswith("A: ")
    assert "2024-06-11" in warning


def test_gap_is_accepted_once_it_leaves_the_window(
    update: Update, store: PriceStore, caplog: pytest.LogCaptureFixture
) -> None:
    later = {"2024-06-17": 105.0, "2024-06-18": 106.0}
    bars = make_bars(CLOSES | later).drop(pd.Timestamp("2024-06-13"))
    provider = FakeProvider({"A": bars})
    update(provider, ["A"], WEDNESDAY)
    update(provider, ["A"], date(2024, 6, 17))  # the window starts on the 13th
    assert closes(store, "A") == [100, 101, 102]
    assert "without" not in caplog.text
    update(provider, ["A"], date(2024, 6, 18))
    assert closes(store, "A") == [100, 101, 102, 104, 105, 106]
    assert "A: accepted a history without 1 sessions: 2024-06-13" in caplog.text


def test_bar_on_a_day_without_session_is_no_gap(
    update: Update, store: PriceStore, caplog: pytest.LogCaptureFixture
) -> None:
    weekend = make_bars(CLOSES | {"2024-06-15": 104.5, "2024-06-17": 105.0})
    report = update(FakeProvider({"A": weekend}), ["A"], date(2024, 6, 17))
    assert closes(store, "A") == [100, 101, 102, 103, 104, 104.5, 105]
    assert report.behind == {}
    assert "without" not in caplog.text


def test_sessions_before_a_new_listing_are_no_gap(update: Update, store: PriceStore) -> None:
    report = update(FakeProvider({"NEW": make_bars({"2024-06-14": 20.0})}), ["NEW"], FRIDAY)
    assert closes(store, "NEW") == [20]
    assert report.behind == {}


def test_history_with_only_bars_after_the_gap_keeps_the_cache(
    update: Update, store: PriceStore
) -> None:
    update(FakeProvider({"A": make_bars(CLOSES)}), ["A"], WEDNESDAY)
    provider = FakeProvider({"A": make_bars({"2024-06-14": 104.0})})
    report = update(provider, ["A"], FRIDAY)
    assert list(report.failed) == ["A"]
    assert closes(store, "A") == [100, 101, 102]


# A full download that replaces a cached history.


def test_much_shorter_history_does_not_replace_the_cache(update: Update, store: PriceStore) -> None:
    long = {"2014-06-12": 50.0} | CLOSES
    update(FakeProvider({"A": make_bars(long)}), ["A"], WEDNESDAY)
    # Thursday directly follows the cached Wednesday, so this is not a gap.
    provider = FakeProvider({"A": make_bars({"2024-06-13": 103.0, "2024-06-14": 104.0})})
    report = update(provider, ["A"], FRIDAY)
    reason = "provider returned a history starting 2024-06-13, cache starts 2014-06-12; cache kept"
    assert report.failed == {"A": reason}
    assert report.refetched == 0
    assert closes(store, "A") == [50, 100, 101, 102]
    status = store.statuses()["A"]
    assert (status.last_error, status.consecutive_failures) == (reason, 0)


def test_history_window_that_moved_on_is_accepted(update: Update, store: PriceStore) -> None:
    before = make_bars({"2010-01-04": 40.0, "2014-06-16": 50.0} | CLOSES)
    store.replace_history("A", before[before.index <= "2024-06-12"], date(2010, 1, 1))
    split = make_bars(
        {"2010-01-04": 20.0, "2014-06-16": 25.0} | CLOSES, split_ratio={"2024-06-13": 2.0}
    )
    report = update(FakeProvider({"A": split}), ["A"], FRIDAY)
    assert (report.refetched, report.failed) == (1, {})
    assert closes(store, "A") == [25, 100, 101, 102, 103, 104]


@pytest.mark.parametrize(("first_day", "accepted"), [("2024-06-20", True), ("2024-06-21", False)])
def test_shrink_tolerance_is_inclusive(
    update: Update, store: PriceStore, first_day: str, accepted: bool
) -> None:
    store.replace_history("A", make_bars({"2024-06-10": 1.0, "2024-06-19": 2.0}), FULL_START)
    days = {str(day): 3.0 for day in weekdays_between(date.fromisoformat(first_day), JUNE_24)}
    report = update(FakeProvider({"A": make_bars(days)}), ["A"], JUNE_24, gap_grace_sessions=1)
    assert (report.refetched == 1) is accepted
    assert (list(report.failed) == []) is accepted


# Provider down: three attempts per batch, and two failed batches abort the run.


def test_provider_down_aborts_the_run(
    update: Update, store: PriceStore, caplog: pytest.LogCaptureFixture
) -> None:
    names = ["A", "B", "C", "D", "E", "F"]
    provider = FakeProvider(
        {name: make_bars(CLOSES) for name in names},
        failures=[PriceProviderError("down")] * 6,
    )
    update(FakeProvider({"F": make_bars(CLOSES)}), ["F"], FRIDAY)
    report = update(provider, names, FRIDAY)
    assert report.aborted
    assert len(provider.requests) == 6
    assert report.failed == dict.fromkeys("ABCD", "down")
    assert report.not_attempted == ["E"]
    assert (report.up_to_date, report.at_target_session) == (1, 1)
    assert set(store.statuses()) == {"A", "B", "C", "D", "F"}
    assert "aborted" in caplog.text
    last = store.runs().iloc[-1]
    assert (last["aborted"], last["tickers_not_attempted"], last["tickers_failed"]) == (1, 1, 4)


def test_abort_also_leaves_pending_full_downloads_alone(update: Update, store: PriceStore) -> None:
    update(FakeProvider({"S": make_bars(CLOSES)}), ["S"], WEDNESDAY)
    split = make_bars(CLOSES, split_ratio={"2024-06-13": 2.0})

    class DownAfterFirst(FakeProvider):
        def fetch_daily(self, tickers: Sequence[str], start: date, end: date) -> PriceBatch:
            if self.requests:
                self._failures.append(PriceProviderError("down"))
            return super().fetch_daily(tickers, start, end)

    report = update(DownAfterFirst({"S": split}), ["S", "A", "B", "C", "D"], FRIDAY)
    assert report.aborted
    assert report.not_attempted == ["S"]
    assert store.statuses()["S"].consecutive_failures == 0
    assert closes(store, "S") == [100, 101, 102]


def test_good_batch_resets_the_abort_counter(update: Update) -> None:
    down = PriceProviderError("down")

    class EveryOtherBatchDown(FakeProvider):
        def fetch_daily(self, tickers: Sequence[str], start: date, end: date) -> PriceBatch:
            if tickers[0] in ("A", "E"):
                self._failures.append(down)
            return super().fetch_daily(tickers, start, end)

    names = list("ABCDEFGH")
    provider = EveryOtherBatchDown({name: make_bars(CLOSES) for name in names})
    report = update(provider, names, FRIDAY)
    assert not report.aborted
    assert list(report.failed) == ["A", "B", "E", "F"]
    assert report.not_attempted == []
    assert report.updated == 4


# Tickers that have been missing for two runs or more get a single attempt.


def test_dead_ticker_is_requested_once_without_waiting(
    update: Update, store: PriceStore, sleeps: list[float]
) -> None:
    provider = FakeProvider({"A": make_bars(CLOSES)})
    update(provider, ["DEAD"], WEDNESDAY)
    update(provider, ["DEAD"], WEDNESDAY)
    assert len(provider.requests) == 6  # below the threshold: three attempts per run
    provider.requests.clear()
    sleeps.clear()

    report = update(provider, ["A", "DEAD"], WEDNESDAY)
    assert provider.requests == [Request(("A", "DEAD"), FULL_START, WEDNESDAY)]
    assert sleeps == []
    assert report.failed == {"DEAD": "not found"}
    assert store.statuses()["DEAD"].consecutive_failures == 3


def test_dead_ticker_that_returns_is_normal_again(update: Update, store: PriceStore) -> None:
    provider = FakeProvider({})
    for _ in range(3):
        update(provider, ["BACK"], WEDNESDAY)
    provider.bars["BACK"] = make_bars(CLOSES)
    assert update(provider, ["BACK"], WEDNESDAY).failed == {}
    assert store.statuses()["BACK"].consecutive_failures == 0


def test_outages_do_not_make_a_ticker_dead(
    update: Update, store: PriceStore, sleeps: list[float]
) -> None:
    for _ in range(3):
        outage = FakeProvider({}, failures=[PriceProviderError("down")] * 3)
        assert update(outage, ["A"], WEDNESDAY).failed == {"A": "down"}
    status = store.statuses()["A"]
    assert (status.last_error, status.consecutive_failures) == ("down", 0)

    sleeps.clear()
    provider = FakeProvider({})
    update(provider, ["A"], WEDNESDAY)
    assert len(provider.requests) == 3
    assert sleeps == [5, 15]
    assert store.statuses()["A"].consecutive_failures == 1


def test_dead_ticker_still_gets_batch_retries(update: Update, sleeps: list[float]) -> None:
    provider = FakeProvider({})
    for _ in range(2):
        update(provider, ["BACK"], WEDNESDAY)
    sleeps.clear()
    retried = FakeProvider({"BACK": make_bars(CLOSES)}, failures=[PriceProviderError("limit")])
    assert update(retried, ["BACK"], WEDNESDAY).failed == {}
    assert sleeps == [5]
