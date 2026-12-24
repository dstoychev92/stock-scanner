from pathlib import Path

import pytest

from stock_scanner.config import Settings
from stock_scanner.universe import (
    canonical_ticker,
    find_member,
    preset_members,
    read_member_list,
    unique_tickers,
)
from stock_scanner.universe_refresh import find_problem


def test_canonical_ticker() -> None:
    assert canonical_ticker(" brk-b ") == "BRK.B"
    assert canonical_ticker("^VIX") == "^VIX"
    assert unique_tickers(["spy", "BRK-B", "", "BRK.B", "SPY"]) == ["SPY", "BRK.B"]


def test_preset_is_a_union_in_stable_order(tmp_path: Path, settings: Settings) -> None:
    (tmp_path / "one.csv").write_text("ticker,name,sector\nB,Bee,X\nNA,Nano,X\n")
    (tmp_path / "two.csv").write_text("ticker,name,sector\nA,Ay,X\nB,Bee again,X\n")
    universe = settings.universe.model_copy(update={"presets": {"both": ["one", "two"]}})
    members = preset_members(universe, "both", tmp_path)
    assert members["ticker"].tolist() == ["B", "NA", "A"]
    assert members["name"].tolist() == ["Bee", "Nano", "Ay"]


def test_unknown_preset(settings: Settings) -> None:
    with pytest.raises(ValueError, match="unknown preset"):
        preset_members(settings.universe, "nope")


def test_committed_lists_pass_the_refresh_checks(settings: Settings) -> None:
    for index, source in settings.universe.refresh.indexes.items():
        assert find_problem(read_member_list(index), source) is None, index


def test_every_preset_loads(settings: Settings) -> None:
    sizes = {
        name: len(preset_members(settings.universe, name)) for name in settings.universe.presets
    }
    assert 1450 <= sizes["sp1500"] <= 1520
    assert sizes["sp500"] < sizes["russell1000"] < sizes["sp1500"]


def test_a_member_of_any_list_is_found(tmp_path: Path, settings: Settings) -> None:
    (tmp_path / "one.csv").write_text("ticker,name,sector\nAAA,Alpha,Tech\n")
    (tmp_path / "two.csv").write_text("ticker,name,sector\nBBB,Beta,Energy\n")
    universe = settings.universe.model_copy(update={"presets": {"a": ["one"], "b": ["two"]}})
    found = find_member(universe, "BBB", tmp_path)
    assert found is not None
    assert (found["name"], found["sector"]) == ("Beta", "Energy")
    assert find_member(universe, "CCC", tmp_path) is None


def test_the_row_of_the_preset_goes_before_other_lists(tmp_path: Path, settings: Settings) -> None:
    (tmp_path / "one.csv").write_text("ticker,name,sector\nAAA,Alpha,Tech\n")
    (tmp_path / "two.csv").write_text("ticker,name,sector\nAAA,Alpha,Information\n")
    universe = settings.universe.model_copy(update={"presets": {"a": ["one"], "b": ["two"]}})
    for preset, sector in ((None, "Tech"), ("a", "Tech"), ("b", "Information"), ("old", "Tech")):
        found = find_member(universe, "AAA", tmp_path, preset)
        assert found is not None
        assert found["sector"] == sector
