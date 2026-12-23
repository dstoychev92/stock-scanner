"""Refreshes the committed index member lists from a public source."""

import io
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pandas as pd
import requests

from stock_scanner.config import IndexSource, UniverseRefreshSettings
from stock_scanner.universe import (
    MEMBER_COLUMNS,
    UNIVERSE_DIR,
    canonical_ticker,
    member_list_path,
)

logger = logging.getLogger(__name__)

# Letters, then an optional one-letter share class. Catches footnote marks and
# table cells that are not tickers.
_TICKER_PATTERN = r"[A-Z]{1,5}(\.[A-Z])?"


class MemberListError(Exception):
    """A member list could not be fetched or read."""


class MemberListSource(Protocol):
    """Provides the current members of an index."""

    def fetch(self, index: str) -> pd.DataFrame:
        """Return the members with the columns ticker, name and sector.

        Raises:
            MemberListError: If the list cannot be fetched or read.
        """
        ...


@dataclass(frozen=True)
class RefreshResult:
    """Outcome of refreshing one index; `problem` is None if the file was written."""

    index: str
    members: int
    problem: str | None = None


class WikipediaSource:
    """Reads member lists from the constituent tables on Wikipedia."""

    def __init__(self, settings: UniverseRefreshSettings) -> None:
        """Remember the page address and column names of every index."""
        self._settings = settings

    def fetch(self, index: str) -> pd.DataFrame:
        """Download the page of an index and read its constituent table."""
        source = self._settings.indexes[index]
        try:
            response = requests.get(
                source.url,
                headers={"User-Agent": self._settings.user_agent},
                timeout=self._settings.timeout_seconds,
            )
            response.raise_for_status()
        except requests.RequestException as error:
            raise MemberListError(f"download failed: {error}") from error
        return parse_member_table(response.text, source)


def parse_member_table(html: str, source: IndexSource) -> pd.DataFrame:
    """Read the first table of a page that has the configured columns.

    Raises:
        MemberListError: If no table has these columns.
    """
    wanted = [source.ticker_column, source.name_column, source.sector_column]
    try:
        tables = pd.read_html(io.StringIO(html), flavor="lxml", keep_default_na=False)
    except ValueError as error:
        raise MemberListError(f"no table found: {error}") from error
    for table in tables:
        # Headers may carry a footnote mark, such as "ICB Industry[2]".
        table.columns = [str(column).split("[")[0].strip() for column in table.columns]
        if set(wanted) <= set(table.columns):
            members = table[wanted].astype(str).apply(lambda column: column.str.strip())
            members.columns = MEMBER_COLUMNS
            # A stray row separator in the page source shows up as an all-blank row.
            members = members[(members != "").any(axis=1)].reset_index(drop=True)
            members["ticker"] = members["ticker"].map(canonical_ticker)
            return members
    raise MemberListError(f"no table with the columns {wanted}")


def find_problem(members: pd.DataFrame, source: IndexSource) -> str | None:
    """Return why a member list is not credible, or None if it passes all checks."""
    tickers = members["ticker"]
    if not source.min_members <= len(members) <= source.max_members:
        return f"{len(members)} members, expected {source.min_members} to {source.max_members}"
    if (tickers.str.strip() == "").any():
        return "empty ticker"
    if tickers.duplicated().any():
        return f"duplicate tickers: {sorted(tickers[tickers.duplicated()].unique())}"
    malformed = tickers[~tickers.str.fullmatch(_TICKER_PATTERN)]
    if not malformed.empty:
        return f"malformed tickers: {sorted(malformed)}"
    return None


def refresh_member_lists(
    indexes: Iterable[str],
    source: MemberListSource,
    settings: UniverseRefreshSettings,
    directory: Path = UNIVERSE_DIR,
) -> list[RefreshResult]:
    """Fetch, check and save the member list of each index.

    A list that cannot be fetched or fails a check is reported and its existing
    file is left as it is.
    """
    results = []
    for index in indexes:
        result = _refresh_one(index, source, settings.indexes[index], directory)
        if result.problem is None:
            logger.info("Member list %s refreshed: %d members", index, result.members)
        else:
            logger.error("Member list %s not refreshed: %s", index, result.problem)
        results.append(result)
    return results


def _refresh_one(
    index: str, source: MemberListSource, limits: IndexSource, directory: Path
) -> RefreshResult:
    try:
        members = source.fetch(index)
    except MemberListError as error:
        return RefreshResult(index, 0, str(error))
    problem = find_problem(members, limits)
    if problem is None:
        path = member_list_path(index, directory)
        temporary = path.with_suffix(".tmp")
        members.sort_values("ticker").to_csv(temporary, index=False, lineterminator="\n")
        temporary.replace(path)
    return RefreshResult(index, len(members), problem)
