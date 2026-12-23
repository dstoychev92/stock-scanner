from pathlib import Path

import pandas as pd
import pytest

from stock_scanner.config import Settings, UniverseRefreshSettings
from stock_scanner.universe import read_member_list
from stock_scanner.universe_refresh import (
    MemberListError,
    parse_member_table,
    refresh_member_lists,
)


class FakeSource:
    def __init__(self, result: list[str] | Exception) -> None:
        self._result = result

    def fetch(self, index: str) -> pd.DataFrame:
        if isinstance(self._result, Exception):
            raise self._result
        return pd.DataFrame({"ticker": self._result, "name": "Name", "sector": "Sector"})


@pytest.fixture
def refresh(settings: Settings) -> UniverseRefreshSettings:
    source = settings.universe.refresh.indexes["sp500"]
    small = source.model_copy(update={"min_members": 2, "max_members": 3})
    return settings.universe.refresh.model_copy(update={"indexes": {"tiny": small}})


def test_good_list_is_written(tmp_path: Path, refresh: UniverseRefreshSettings) -> None:
    [result] = refresh_member_lists(["tiny"], FakeSource(["BRK.B", "AAA"]), refresh, tmp_path)
    assert result.problem is None
    assert result.members == 2
    assert read_member_list("tiny", tmp_path)["ticker"].tolist() == ["AAA", "BRK.B"]


@pytest.mark.parametrize(
    ("fetched", "problem"),
    [
        (["AAA"], "expected 2 to 3"),
        (["AAA", "BBB", "CCC", "DDD"], "expected 2 to 3"),
        (["AAA", ""], "empty ticker"),
        (["AAA", "AAA"], "duplicate"),
        (["AAA", "BBB[1]"], "malformed"),
        (MemberListError("page is gone"), "page is gone"),
    ],
)
def test_bad_list_leaves_the_file_alone(
    tmp_path: Path,
    refresh: UniverseRefreshSettings,
    fetched: list[str] | Exception,
    problem: str,
) -> None:
    file = tmp_path / "tiny.csv"
    file.write_text("ticker,name,sector\nOLD,Old,X\n")
    [result] = refresh_member_lists(["tiny"], FakeSource(fetched), refresh, tmp_path)
    assert result.problem is not None
    assert problem in result.problem
    assert file.read_text() == "ticker,name,sector\nOLD,Old,X\n"
    assert list(tmp_path.iterdir()) == [file]


def test_table_is_found_and_cleaned(settings: Settings) -> None:
    html = """
    <table><tr><th>Year</th></tr><tr><td>2024</td></tr></table>
    <table>
      <tr><th>Symbol</th><th>Security[1]</th><th>GICS Sector[2]</th><th>Other</th></tr>
      <tr><td>BRK-B</td><td>Berkshire</td><td>Financials</td><td>x</td></tr>
      <tr><td>NA</td><td>Nano</td><td>Technology</td><td>x</td></tr>
      <tr><td></td><td></td><td></td><td></td></tr>
    </table>"""
    members = parse_member_table(html, settings.universe.refresh.indexes["sp500"])
    assert members.to_dict("list") == {
        "ticker": ["BRK.B", "NA"],
        "name": ["Berkshire", "Nano"],
        "sector": ["Financials", "Technology"],
    }


def test_page_without_the_table_is_an_error(settings: Settings) -> None:
    source = settings.universe.refresh.indexes["sp500"]
    for html in ("<p>moved</p>", "<table><tr><th>Year</th></tr><tr><td>2024</td></tr></table>"):
        with pytest.raises(MemberListError):
            parse_member_table(html, source)
