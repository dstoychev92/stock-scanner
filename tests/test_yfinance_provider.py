"""The adapter, with `yfinance.download` replaced.

The canned results have the shape that yfinance 1.9.0 returns: ticker on the first
column level, a missing ticker as empty columns without the two action columns, and
the reason for it only in yfinance's log.
"""

import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yfinance
from yfinance.exceptions import YFRateLimitError

from stock_scanner.config import Settings
from stock_scanner.prices.provider import BAR_COLUMNS, PriceProviderError
from stock_scanner.prices.yfinance_provider import (
    YFinanceProvider,
    from_yahoo_symbol,
    to_yahoo_symbol,
)

START = date(2024, 6, 10)
END = date(2024, 6, 12)
DAYS = pd.DatetimeIndex(["2024-06-10", "2024-06-11", "2024-06-12"], name="Date")
PRICES = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
MISSING = "YFTzMissingError('possibly delisted; no timezone found')"
RATE_LIMITED = "YFRateLimitError('Too Many Requests. Rate limited. Try after a while.')"

FakeDownload = Callable[..., dict[str, object]]


def raw(closes: list[float], volume: float = 1000, split: float = 0.0) -> pd.DataFrame:
    frame = pd.DataFrame({column: closes for column in PRICES}, index=DAYS)
    frame["Adj Close"] = frame["Close"] / 2
    frame["Volume"] = volume
    frame["Dividends"] = 0.0
    frame["Stock Splits"] = [0.0, split, 0.0]
    return frame


def raw_missing() -> pd.DataFrame:
    return pd.DataFrame(np.nan, index=DAYS, columns=PRICES)


@pytest.fixture
def provider(tmp_path: Path, settings: Settings) -> YFinanceProvider:
    return YFinanceProvider(
        settings.prices.yfinance.model_copy(update={"cache_dir": tmp_path / "yf"})
    )


@pytest.fixture
def fake_download(monkeypatch: pytest.MonkeyPatch) -> FakeDownload:
    def install(
        frames: dict[str, pd.DataFrame],
        errors: dict[str, list[str]] | None = None,
        raises: Exception | None = None,
    ) -> dict[str, object]:
        call: dict[str, object] = {}

        def download(tickers: list[str], **options: object) -> pd.DataFrame:
            call.update(options, tickers=tickers)
            if raises is not None:
                raise raises
            log = logging.getLogger("yfinance")
            for reason, symbols in (errors or {}).items():
                log.error("\n%.f Failed downloads:", len(symbols))
                log.error(f"{symbols}: {reason}")
            return pd.concat(frames, axis=1, names=["Ticker", "Price"])

        monkeypatch.setattr(yfinance, "download", download)
        return call

    return install


def test_symbols_convert_both_ways() -> None:
    for canonical, yahoo in [("BRK.B", "BRK-B"), ("AAPL", "AAPL"), ("^VIX", "^VIX")]:
        assert to_yahoo_symbol(canonical) == yahoo
        assert from_yahoo_symbol(yahoo) == canonical


def test_result_is_normalised(provider: YFinanceProvider, fake_download: FakeDownload) -> None:
    call = fake_download(
        {
            "BRK-B": raw([10, 11, 12], split=2.0),
            "^VIX": raw([13, np.nan, 14], volume=0),
            "NOPE": raw_missing(),
        },
        errors={MISSING: ["NOPE"]},
    )
    batch = provider.fetch_daily(["BRK.B", "^VIX", "NOPE"], START, END)

    assert call["tickers"] == ["BRK-B", "^VIX", "NOPE"]
    assert (call["start"], call["end"]) == ("2024-06-10", "2024-06-13")
    assert (call["auto_adjust"], call["actions"]) == (False, True)

    assert set(batch.bars) == {"BRK.B", "^VIX"}
    brk = batch.bars["BRK.B"]
    assert list(brk.columns) == BAR_COLUMNS
    assert list(brk.index) == list(DAYS)
    assert brk["close"].tolist() == [10, 11, 12]
    assert brk["adj_close"].tolist() == [5, 5.5, 6]
    assert brk["split_ratio"].tolist() == [0, 2, 0]
    assert batch.bars["^VIX"]["close"].tolist() == [13, 14]
    assert batch.bars["^VIX"]["volume"].tolist() == [0, 0]
    assert batch.errors == {"NOPE": MISSING}


def test_only_missing_tickers_is_not_a_request_failure(
    provider: YFinanceProvider, fake_download: FakeDownload
) -> None:
    fake_download({"NOPE": raw_missing().iloc[:0]}, errors={MISSING: ["NOPE"]})
    batch = provider.fetch_daily(["NOPE"], START, END)
    assert batch.bars == {}
    assert batch.errors == {"NOPE": MISSING}


@pytest.mark.parametrize("reason", [RATE_LIMITED, "Timeout('Failed to perform, curl: (28)')"])
def test_logged_request_failure_is_raised(
    provider: YFinanceProvider, fake_download: FakeDownload, reason: str
) -> None:
    empty = raw_missing().iloc[:0]
    fake_download({"A": empty, "BRK-B": empty}, errors={reason: ["A", "BRK-B"]})
    with pytest.raises(PriceProviderError, match=reason.split("(")[0]):
        provider.fetch_daily(["A", "BRK.B"], START, END)


def test_raised_rate_limit_is_translated(
    provider: YFinanceProvider, fake_download: FakeDownload
) -> None:
    fake_download({}, raises=YFRateLimitError())
    with pytest.raises(PriceProviderError, match="Too Many Requests"):
        provider.fetch_daily(["A"], START, END)


def test_partly_rate_limited_batch_keeps_its_data(
    provider: YFinanceProvider, fake_download: FakeDownload
) -> None:
    fake_download({"A": raw([1, 2, 3]), "B": raw_missing()}, errors={RATE_LIMITED: ["B"]})
    batch = provider.fetch_daily(["A", "B"], START, END)
    assert set(batch.bars) == {"A"}
    assert batch.errors == {"B": RATE_LIMITED}


def test_bar_without_a_close_is_skipped_with_a_warning(
    provider: YFinanceProvider, fake_download: FakeDownload, caplog: pytest.LogCaptureFixture
) -> None:
    unfinished = raw([1, 2, 3])
    unfinished.loc["2024-06-12", ["Close", "Adj Close"]] = np.nan
    fake_download({"A": unfinished})
    assert len(provider.fetch_daily(["A"], START, END).bars["A"]) == 2
    assert "without a close" in caplog.text


def test_single_ticker_request(provider: YFinanceProvider, monkeypatch: pytest.MonkeyPatch) -> None:
    # Copied from a real answer of yfinance 1.9.0: also for one ticker the columns
    # have two levels, and the volume is an integer.
    columns = [*PRICES, "Dividends", "Stock Splits"]
    table = pd.DataFrame(
        [
            [410.420013, 411.239990, 407.380005, 411.079987, 411.079987, 3438900, 0.0, 0.0],
            [411.279999, 415.880005, 409.850006, 413.720001, 413.720001, 2942100, 0.0, 0.0],
        ],
        index=pd.DatetimeIndex(["2024-06-06", "2024-06-07"], name="Date").as_unit("s"),
        columns=pd.MultiIndex.from_product([["BRK-B"], columns], names=["Ticker", "Price"]),
    ).astype({("BRK-B", "Volume"): "int64"})
    monkeypatch.setattr(yfinance, "download", lambda tickers, **options: table)

    batch = provider.fetch_daily(["BRK.B"], date(2024, 6, 6), date(2024, 6, 7))
    assert batch.errors == {}
    [(ticker, bars)] = batch.bars.items()
    assert ticker == "BRK.B"
    assert list(bars.columns) == BAR_COLUMNS
    assert bars.loc["2024-06-07"].tolist() == [
        411.279999, 415.880005, 409.850006, 413.720001, 413.720001, 2942100, 0, 0
    ]  # fmt: skip


class FakeTicker:
    """Stands in for `yfinance.Ticker`, which knows a price for BRK-B only."""

    def __init__(self, symbol: str) -> None:
        self._symbol = symbol

    def get_history_metadata(self) -> dict[str, object]:
        if self._symbol == "DOWN":
            raise YFRateLimitError
        if self._symbol != "BRK-B":
            return {"symbol": self._symbol}
        return {"regularMarketPrice": 412.5, "regularMarketTime": 1718395200}


def test_quote(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(yfinance, "Ticker", FakeTicker)
    provider = YFinanceProvider(settings.prices.yfinance)
    quote = provider.fetch_quote("BRK.B")
    assert quote.price == 412.5
    assert quote.time.isoformat() == "2024-06-14T20:00:00+00:00"
    for ticker in ("NOPE", "DOWN"):
        with pytest.raises(PriceProviderError):
            provider.fetch_quote(ticker)
