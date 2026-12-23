from datetime import date

from stock_scanner.prices.coverage import cache_coverage
from stock_scanner.prices.store import PriceStore
from tests.helpers import make_bars

START = date(2014, 6, 12)


def test_stale_and_thin_tickers_are_found(store: PriceStore) -> None:
    long = {f"2024-06-1{n}": 10.0 for n in range(4)}
    store.replace_history("FULL", make_bars(long), START)
    store.replace_history("ALSO", make_bars(long), START)
    store.replace_history("THIN", make_bars({"2024-06-13": 10}), START)
    store.replace_history("NEWER", make_bars(long | {"2024-06-14": 10}), START)
    store.replace_history("STALE", make_bars({"2024-06-10": 10, "2024-06-11": 10}), START)
    store.replace_history("OLDEST", make_bars({f"2024-05-1{n}": 10 for n in range(4)}), START)
    store.record_failure("NEVER", "not found", missing=True)

    coverage = cache_coverage(store, thin_history_rows=4)
    assert (coverage.common_last_date, coverage.at_common_date) == (date(2024, 6, 13), 3)
    assert [entry.ticker for entry in coverage.stale] == ["OLDEST", "STALE"]
    assert [(entry.ticker, entry.rows) for entry in coverage.thin] == [("THIN", 1), ("STALE", 2)]
    assert "NEVER" not in [entry.ticker for entry in coverage.tickers]
    assert (coverage.first_date, coverage.last_date) == (date(2024, 5, 10), date(2024, 6, 14))
    assert coverage.total_rows == 4 + 4 + 1 + 5 + 2 + 4


def test_equally_common_dates_give_the_later_one(store: PriceStore) -> None:
    store.replace_history("OLD", make_bars({"2024-06-10": 10}), START)
    store.replace_history("NEW", make_bars({"2024-06-11": 10}), START)
    assert cache_coverage(store, 1).common_last_date == date(2024, 6, 11)


def test_empty_cache(store: PriceStore) -> None:
    coverage = cache_coverage(store, 250)
    assert (coverage.tickers, coverage.common_last_date, coverage.at_common_date) == ([], None, 0)
