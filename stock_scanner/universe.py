"""Universe presets: which tickers belong to the chosen list of stocks.

Tickers are in canonical form everywhere in the application: upper case, with a
dot before a share class (`BRK.B`). Each price provider converts to its own form.
"""

from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from stock_scanner.config import UniverseSettings

UNIVERSE_DIR = Path(__file__).resolve().parent / "resources" / "universes"
MEMBER_COLUMNS = ["ticker", "name", "sector"]


def canonical_ticker(raw: str) -> str:
    """Return a ticker in canonical form, for example `brk-b` as `BRK.B`."""
    return raw.strip().upper().replace("-", ".")


def unique_tickers(tickers: Iterable[str]) -> list[str]:
    """Return canonical tickers without blanks or duplicates, in their first order."""
    canonical = (canonical_ticker(ticker) for ticker in tickers)
    return list(dict.fromkeys(ticker for ticker in canonical if ticker))


def member_list_path(index: str, directory: Path = UNIVERSE_DIR) -> Path:
    """Return the CSV file that holds the members of one index."""
    return directory / f"{index}.csv"


def read_member_list(index: str, directory: Path = UNIVERSE_DIR) -> pd.DataFrame:
    """Read one index member list with the columns ticker, name and sector."""
    path = member_list_path(index, directory)
    # keep_default_na=False: "NA" and "NAN" are possible tickers, not missing values.
    return pd.read_csv(path, dtype=str, keep_default_na=False)[MEMBER_COLUMNS]


def find_member(
    settings: UniverseSettings,
    ticker: str,
    directory: Path = UNIVERSE_DIR,
    preset: str | None = None,
) -> pd.Series | None:
    """Return the row of a ticker in any member list; None if it is in none.

    The lists can name the sector of a stock differently. The row is the one that a scan of
    `preset` uses, if the ticker is in it, else the first one in the order of the presets.
    """
    lists = [settings.presets.get(preset, []), *settings.presets.values()]
    for index in dict.fromkeys(name for names in lists for name in names):
        members = read_member_list(index, directory).set_index("ticker")
        if ticker in members.index:
            return members.loc[ticker]
    return None


def preset_members(
    settings: UniverseSettings, preset: str | None = None, directory: Path = UNIVERSE_DIR
) -> pd.DataFrame:
    """Return the members of a preset: the union of its lists without duplicates.

    Args:
        settings: Universe settings with the preset definitions.
        preset: Preset name; the configured one if omitted.
        directory: Folder with the member lists.

    Raises:
        ValueError: If the preset is not defined.
    """
    name = settings.preset if preset is None else preset
    if name not in settings.presets:
        raise ValueError(f"unknown preset {name!r}; known: {sorted(settings.presets)}")
    lists = [read_member_list(index, directory) for index in settings.presets[name]]
    return pd.concat(lists).drop_duplicates("ticker", ignore_index=True)
