"""Name and sector of any stock, also of one that is not in the scanned list."""

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from stock_scanner.config import Settings
from stock_scanner.storage.profile_store import ProfileStore
from stock_scanner.universe import UNIVERSE_DIR, find_member

UNKNOWN_SECTOR = "Unknown"


@dataclass(frozen=True)
class StockIdentity:
    """How a stock is called and where it belongs.

    Attributes:
        name: The company name; the ticker if none is known.
        sector: The sector to show.
        ranked_sector: The sector that its quality is ranked in. That of a profile does not count
            here: its source divides companies in another way.
    """

    name: str
    sector: str
    ranked_sector: str


def stock_identity(
    ticker: str, settings: Settings, preset: str, directory: Path = UNIVERSE_DIR
) -> StockIdentity:
    """Return name and sector from the member lists, else from the stored company profile.

    Args:
        ticker: Canonical ticker.
        settings: Application settings.
        preset: The preset whose lists come first (`find_member`).
        directory: Folder with the member lists.
    """
    listed = find_member(settings.universe, ticker, directory, preset)
    if listed is not None:
        return StockIdentity(listed["name"], listed["sector"], listed["sector"])
    with closing(ProfileStore(settings.storage.app_db)) as store:
        stored = store.newest(ticker)
    if stored is None:
        return StockIdentity(ticker, UNKNOWN_SECTOR, UNKNOWN_SECTOR)
    profile = stored.profile
    return StockIdentity(profile.name or ticker, profile.sector or UNKNOWN_SECTOR, UNKNOWN_SECTOR)
