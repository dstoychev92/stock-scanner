"""The portfolio in the web API, the CSV files and the commands."""

import csv
import io
import logging
import re
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stock_scanner import cli
from stock_scanner.api.app import create_app
from stock_scanner.config import Settings
from stock_scanner.portfolio import texts
from stock_scanner.portfolio.export import positions_csv, transactions_csv
from stock_scanner.portfolio.view import load_adjusted_transactions, load_portfolio
from tests.check_helpers import CheckWorld
from tests.portfolio_helpers import BUY, SATURDAY_NOON, SELL, cache, filled_form, record
from tests.test_portfolio_calculation import sample_portfolio

ROUTE = "/api/portfolio/transactions"


def client_of(settings: Settings, folder: Path) -> TestClient:
    app = create_app(settings, universe_dir=folder, web_dist=folder / "dist")
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture
def client(small: Settings, tmp_path: Path) -> TestClient:
    """The app with cached prices of ABC and the index, and without a scan."""
    for ticker in ("ABC", "SPY"):
        cache(small, ticker, {"2024-01-02": 10.0, "2024-06-14": 12.5})
    return client_of(small, tmp_path)


def body(**changes: object) -> dict[str, object]:
    values = {"ticker": "ABC", "kind": "buy", "date": "2024-01-02", "price": 10, "shares": 5}
    return {key: value for key, value in (values | changes).items() if value is not None}


def values(**changes: object) -> dict[str, object]:
    return {key: value for key, value in body(**changes).items() if key not in ("ticker", "kind")}


# The API


def test_an_empty_portfolio(client: TestClient, small: Settings) -> None:
    found = client.get("/api/portfolio").json()
    assert found["open_positions"] == found["closed_positions"] == found["broken"] == []
    assert found["totals"]["invested"] == 0
    assert found["totals"]["index"] is None
    assert found["notes"] == texts.portfolio_notes(small)
    assert (found["currency"], found["benchmark"]) == ("USD", "SPY")


def test_the_sample_in_the_api(small: Settings, tmp_path: Path) -> None:
    sample_portfolio(small)
    found = client_of(small, tmp_path).get("/api/portfolio").json()
    (abc,), (xyz,) = found["open_positions"], found["closed_positions"]
    assert (abc["shares"], abc["average_cost"], abc["cost_basis"]) == (75, 110.16, 8262)
    assert abc["valuation"] == {
        "price": 125.4,
        "price_date": "2024-06-14",
        "value": 9405,
        "unrealised": 1143,
        "unrealised_return": pytest.approx(1143 / 8262),
    }
    assert (abc["realised"], abc["index"]["difference"]) == (491.5, -559.75)
    assert abc["index"]["figures"]["value"] == 10094.625
    assert (xyz["realised"], xyz["valuation"], xyz["closed_on"]) == (-87.5, None, "2024-05-06")
    assert found["totals"]["realised"] == 404
    (split,) = abc["splits"]
    assert (split["date"], split["ratio_text"], split["applied"]) == ("2024-03-01", "4:1", True)
    assert (split["is_doubtful"], split["decided_by_user"]) == (False, False)


def test_record_change_and_delete(client: TestClient) -> None:
    answer = client.post(ROUTE, json=body(strategy="short_term", fees=1, note="Test"))
    assert answer.status_code == 201
    stored = answer.json()
    assert stored["transaction"]["money"] == 51
    assert stored["snapshot"]["state"] == "no_scan"
    assert stored["snapshot"]["message"] == texts.NO_SCAN_THEN_TEXT
    assert stored["snapshot"]["strategy"] == "short_term"
    number = stored["transaction"]["id"]

    changed = client.put(f"{ROUTE}/{number}", json=values(price="10.10", shares=6))
    assert changed.status_code == 200
    assert changed.json()["transaction"]["money"] == 60.6
    assert changed.json()["snapshot"] == stored["snapshot"]

    sold = client.post(ROUTE, json=body(kind="sell", date="2024-06-14", amount=25, shares=None))
    assert (sold.status_code, sold.json()["snapshot"]) == (201, None)
    assert sold.json()["transaction"]["shares"] == 2.5

    detail = client.get(f"/api/portfolio/positions/{number}").json()
    assert [entry["shares_after"] for entry in detail["movements"]] == [6, 3.5]
    assert detail["position"]["purchases"][0]["plan"]["name"] == "Short-term plan"

    assert client.delete(f"{ROUTE}/{sold.json()['transaction']['id']}").status_code == 204
    assert client.delete(f"{ROUTE}/{number}").status_code == 204
    assert client.get(f"/api/portfolio/positions/{number}").status_code == 404
    assert client.get("/api/portfolio").json()["open_positions"] == []


def test_refusals_are_sentences(client: TestClient) -> None:
    client.post(ROUTE, json=body())
    sale = client.post(ROUTE, json=body(kind="sell", date="2024-02-01")).json()
    number = sale["transaction"]["id"]
    oversold = "On 2024-02-01 more shares of ABC would be sold than were held."
    late = "On 2024-02-02 more shares of ABC would be sold than were held."
    for answer, code, message in (
        (client.post(ROUTE, json=body(kind="sell", date="2024-02-02", shares=1)), 409, late),
        (client.put(f"{ROUTE}/{number}", json=values(date="2024-02-01", shares=6)), 409, oversold),
        (client.delete(f"{ROUTE}/1"), 409, oversold),
        (client.post(ROUTE, json=body(price=0)), 400, "The price must be above zero."),
        (client.post(ROUTE, json=body(date="2999-01-01")), 400, texts.FUTURE_TEXT),
        (client.post(ROUTE, json=body(amount=5)), 400, texts.SHARES_OR_AMOUNT_TEXT),
        (client.post(ROUTE, json=body(ticker="NOPE")), 404, "NOPE is not known"),
        (client.put(f"{ROUTE}/99", json=values()), 404, "no transaction 99"),
        (client.delete(f"{ROUTE}/99"), 404, "no transaction 99"),
        (client.get("/api/portfolio/positions/99"), 404, "99"),
        (client.get("/api/portfolio/prefill/NOPE"), 404, "NOPE is not known"),
    ):
        assert answer.status_code == code
        assert message in answer.json()["detail"]
    assert client.post(ROUTE, json=body(price="ten")).status_code == 422
    assert client.post(ROUTE, content="ticker=ABC").status_code == 422


def test_prefill(client: TestClient) -> None:
    client.post(ROUTE, json=body(shares=1.5))
    found = client.get("/api/portfolio/prefill/abc").json()
    assert (found["ticker"], found["price"], found["price_date"]) == ("ABC", 12.5, "2024-06-14")
    assert (found["shares_held"], found["best_strategy"]) == (1.5, None)
    assert abs(date.fromisoformat(found["today"]) - date.today()) <= timedelta(days=1)
    member = client.get("/api/portfolio/prefill/AAA").json()
    assert (member["price"], member["price_date"], member["shares_held"]) == (None, None, 0)


def test_all_shares_can_be_sold_as_they_are_filled_in(small: Settings, tmp_path: Path) -> None:
    cache(small, "SPY", {"2024-01-02": 10.0, "2024-06-14": 12.5})
    cache(small, "ABC", {"2024-01-02": 10.0, "2024-06-14": 12.5}, splits={"2024-06-14": 1 / 3})
    client = client_of(small, tmp_path)
    client.post(ROUTE, json=body(shares=10))
    held = client.get("/api/portfolio/prefill/ABC").json()["shares_held"]
    assert held == 3.33333333
    sale = body(kind="sell", date="2024-06-14", shares=str(held))
    assert client.post(ROUTE, json=sale).status_code == 201
    assert client.get("/api/portfolio").json()["open_positions"] == []


def test_the_notes_of_the_forms(client: TestClient) -> None:
    assert client.get("/api/meta").json()["portfolio"] == {
        "record_note": texts.RECORD_NOTE,
        "strategy_note": texts.STRATEGY_NOTE,
        "edit_note": texts.EDIT_NOTE,
        "delete_note": texts.DELETE_NOTE,
    }


def test_a_rated_stock_in_the_api(world: CheckWorld) -> None:
    client = client_of(world.settings, world.folder)
    snapshot = client.post(
        ROUTE, json=body(ticker="AAA", date="2024-06-14", price=400, strategy="long_term")
    ).json()["snapshot"]
    assert (snapshot["state"], snapshot["scan_date"]) == ("rated", "2024-06-14")
    assert snapshot["message"] is None
    assert "the day of the purchase" in snapshot["date_note"]
    assert len(snapshot["ratings"]) == 3
    assert snapshot["outlook"]["is_sample"]
    assert snapshot["plan"]["day"] == "2024-06-14"
    (position,) = client.get("/api/portfolio").json()["open_positions"]
    assert [entry["base"] for entry in position["ratings_now"]["ratings"]] == [
        entry["base"] for entry in snapshot["ratings"]
    ]
    later = client.post(ROUTE, json=body(ticker="AAA", date="2024-06-17", price=400)).json()
    assert later["snapshot"]["date_note"] is None
    early = client.post(ROUTE, json=body(ticker="AAA", date="2024-06-03", price=400)).json()
    assert "after the fact" in early["snapshot"]["date_note"]


@pytest.fixture
def spin_off(small: Settings, tmp_path: Path) -> TestClient:
    """The app with 4 shares of HON from before a doubtful split."""
    cache(small, "SPY", {"2024-01-02": 10.0, "2024-06-14": 12.5})
    cache(small, "HON", {"2024-01-02": 250.0, "2024-06-14": 234.0}, splits={"2024-06-14": 0.9535})
    record(small, "HON", BUY, filled_form("2024-01-02", "254", "4"))
    return client_of(small, tmp_path)


def test_a_decision_about_a_split(spin_off: TestClient) -> None:
    route = "/api/portfolio/splits/HON/2024-06-14"

    def state() -> tuple[object, ...]:
        found = spin_off.get("/api/portfolio").json()
        (position,) = found["open_positions"]
        (split,) = position["splits"]
        flags = split["applied"], split["decided_by_user"], split["is_waiting"]
        return position["shares"], *flags, len(found["totals"]["waiting_splits"])

    assert state() == (4, False, False, True, 1)
    answer = spin_off.put(route, json={"applied": True})
    assert answer.status_code == 200
    split = answer.json()
    assert (split["new_shares"], split["old_shares"], split["is_doubtful"]) == (1907, 2000, True)
    assert state() == (3.814, True, True, False, 0)
    rows = csv.DictReader(io.StringIO(spin_off.get("/api/portfolio/export/transactions.csv").text))
    assert [row["applied_splits"] for row in rows] == ["2024-06-14 0.9535:1"]
    assert spin_off.put(route, json={"applied": False}).is_success
    assert state() == (4, False, True, False, 0)

    unknown = spin_off.put("/api/portfolio/splits/HON/2024-06-13", json={"applied": True})
    assert (unknown.status_code, "No split of HON" in unknown.json()["detail"]) == (404, True)
    assert spin_off.put(route, json={"applied": "yes"}).status_code == 422
    sale = body(ticker="HON", kind="sell", date="2024-06-14", price=234, shares=4)
    assert spin_off.post(ROUTE, json=sale).status_code == 201
    refused = spin_off.put(route, json={"applied": True})
    assert (refused.status_code, "more shares of HON" in refused.json()["detail"]) == (409, True)


def test_the_csv_routes(client: TestClient) -> None:
    client.post(ROUTE, json=body(note="a, b"))
    for name, columns in (("transactions.csv", 13), ("positions.csv", 25)):
        answer = client.get(f"/api/portfolio/export/{name}")
        assert answer.headers["content-type"] == "text/csv; charset=utf-8"
        assert answer.headers["content-disposition"] == f'attachment; filename="{name}"'
        rows = list(csv.reader(io.StringIO(answer.text)))
        assert [len(row) for row in rows] == [columns] * 2


# The files


def test_the_content_of_the_csv_files(small: Settings) -> None:
    view = sample_portfolio(small)
    entries = load_adjusted_transactions(small)
    rows = list(csv.DictReader(io.StringIO(transactions_csv(entries, 8))))
    assert [row["ticker"] for row in rows] == ["ABC", "XYZ", "ABC", "ABC", "XYZ", "ABC"]
    first = rows[0]
    assert (first["kind"], first["date"]) == ("buy", "2024-01-10")
    assert (first["price"], first["shares"], first["fees"]) == ("400", "10", "5")
    assert (first["split_adjusted_shares"], first["split_adjusted_price"]) == ("40", "100")

    assert (first["applied_splits"], rows[-1]["applied_splits"]) == ("2024-03-01 4:1", "")

    abc, xyz = csv.DictReader(io.StringIO(positions_csv(view, "SPY", 8)))
    assert (abc["status"], abc["shares"], abc["average_cost"]) == ("open", "75", "110.1600")
    assert (abc["cost_basis"], abc["value"], abc["unrealised"]) == (
        "8262.00",
        "9405.00",
        "1143.00",
    )
    assert (abc["realised"], abc["difference_to_index"]) == ("491.50", "-559.75")
    assert (xyz["status"], xyz["value"], xyz["closed_on"]) == ("closed", "", "2024-05-06")
    assert (xyz["total_cost"], xyz["realised"]) == ("1502.50", "-87.50")
    # Plain decimals with a point: no thousands separator and no exponent.
    numbers = [value for row in (*rows, abc, xyz) for value in row.values()]
    assert not any(re.fullmatch(r"-?\d+(,\d|[eE])\S*", value) for value in numbers)


def test_empty_files_have_a_header(small: Settings) -> None:
    assert transactions_csv([], 8).count("\n") == 1
    assert positions_csv(load_portfolio(small, SATURDAY_NOON), "SPY", 8).count("\n") == 1


# The commands


@pytest.fixture
def command(
    small: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    restore_logging: None,
) -> Callable[..., tuple[int, str]]:
    monkeypatch.setattr(cli, "load_settings", lambda: small)
    monkeypatch.setattr(cli, "UNIVERSE_DIR", tmp_path)

    def run(*arguments: str) -> tuple[int, str]:
        capsys.readouterr()
        code = cli.main(["portfolio", *arguments])
        return code, capsys.readouterr().out

    return run


def test_the_commands(
    command: Callable[..., tuple[int, str]], small: Settings, tmp_path: Path
) -> None:
    for ticker in ("ABC", "SPY"):
        cache(small, ticker, {"2024-01-02": 10.0, "2024-06-14": 12.5})
    assert command("show") == (0, "Nothing is recorded yet.\n")
    buy = ("buy", "--ticker", "abc", "--date", "2024-01-02", "--price", "10")
    code, out = command(*buy, "--amount", "1000", "--fees", "1", "--strategy", "short_term")
    assert (code, "Recorded purchase 1: ABC, 100 shares at 10" in out) == (0, True)
    assert "1,001.00 with fees" in out
    sell = ("sell", "--ticker", "ABC", "--date", "2024-06-14", "--price", "12.50", "--shares")
    assert command(*sell, "40")[0] == 0
    code, out = command(*sell, "61")
    assert (code, out) == (
        1,
        "On 2024-06-14 more shares of ABC would be sold than were held.\n",
    )

    code, out = command("show")
    assert code == 0
    # Realised: 40 x 12.50 - 40 x 10.01 = 99.60. Left: 60 x 10.01 = 600.60, worth 750.
    for text in ("600.60", "750.00", "+149.40", "+99.60", texts.portfolio_notes(small)[0]):
        assert text in out
    code, out = command("position", "--ticker", "ABC")
    assert code == 0
    assert "Short-term plan, set from the price paid:" in out
    assert command("position", "--ticker", "XYZ") == (1, "Nothing is recorded for XYZ.\n")

    assert command("export", "--out", str(tmp_path / "files"))[0] == 0
    assert (tmp_path / "files" / "transactions.csv").read_text("utf-8").startswith("id,ticker")
    assert (tmp_path / "files" / "positions.csv").read_text("utf-8").startswith("ticker,")


def test_the_split_command(command: Callable[..., tuple[int, str]], spin_off: TestClient) -> None:
    split = ("split", "--ticker", "hon", "--date", "2024-06-14")
    out = command("show")[1]
    assert "1 split of HON was not applied; check it." in out
    assert "until you decide" in command("position", "--ticker", "HON")[1]
    code, out = command(*split, "--apply")
    assert (code, "in new shares, as you decided." in out) == (0, True)
    assert "3.814" in command("show")[1]
    code, out = command(*split, "--ignore")
    assert (code, "not applied, as you decided." in out) == (0, True)
    code, out = command("split", "--ticker", "HON", "--date", "2024-06-13", "--apply")
    assert (code, out) == (1, "No split of HON on 2024-06-13 is known.\n")
    with pytest.raises(SystemExit):
        command(*split)


@pytest.mark.parametrize(
    "arguments",
    [
        ["buy", "--ticker", "ABC", "--price", "10"],
        ["buy", "--ticker", "ABC", "--price", "ten", "--shares", "1"],
        ["buy", "--ticker", "ABC", "--price", "10", "--shares", "1", "--amount", "10"],
        ["sell", "--ticker", "ABC", "--price", "10", "--shares", "1", "--strategy", "short_term"],
    ],
)
def test_wrong_arguments(command: Callable[..., tuple[int, str]], arguments: list[str]) -> None:
    with pytest.raises(SystemExit):
        command(*arguments)


# Privacy


def test_the_api_logs_no_number(
    client: TestClient, small: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    client.post(ROUTE, json=body(price=7654.32, shares=98765))
    client.post(ROUTE, json=body(kind="sell", price=7654.32, shares=98766))
    for path in ("", "/positions/1", "/prefill/ABC", "/export/transactions.csv"):
        assert client.get(f"/api/portfolio{path}").is_success
    assert not any(
        number in entry.getMessage() for entry in caplog.records for number in ("7654", "9876")
    )


def test_a_repeated_purchase_after_a_full_sale(small: Settings) -> None:
    cache(small, "ABC", {"2024-01-02": 10.0, "2024-06-14": 12.5})
    record(small, "ABC", BUY, filled_form("2024-01-02", "10", "5"))
    record(small, "ABC", SELL, filled_form("2024-02-02", "11", "5"))
    record(small, "ABC", BUY, filled_form("2024-03-02", "12", "5"))
    view = load_portfolio(small, SATURDAY_NOON)
    assert [entry.position.id for entry in view.open_positions] == [3]
    assert [entry.position.id for entry in view.closed_positions] == [1]
    # What was bought before it belongs to the other position.
    assert len(view.open_positions[0].purchases) == 1
