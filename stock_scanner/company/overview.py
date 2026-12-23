"""What is stored about the companies of a preset: quality ratings, ages and gaps."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from stock_scanner.company.figures import FIGURES, PE_FIGURE, has_loss
from stock_scanner.config import Settings
from stock_scanner.quality import CompanyQuality, rate_quality
from stock_scanner.storage.company_store import CompanySnapshot, CompanyStore, FetchFailure


@dataclass(frozen=True)
class PresetQuality:
    """The quality ratings of a preset.

    Attributes:
        snapshots: The snapshot of every member that has one recent enough to be used.
        ratings: The rating of every member, also of those without a snapshot.
    """

    snapshots: dict[str, CompanySnapshot]
    ratings: dict[str, CompanyQuality]


@dataclass(frozen=True)
class FiguresCoverage:
    """How complete the stored figures of a preset are.

    Attributes:
        members: Number of stocks of the preset.
        with_figures: Those with a snapshot, however old.
        usable: Those whose snapshot is recent enough to be used.
        due: Those that the next update would download, the ones without figures included.
        oldest: When the oldest of the newest snapshots was downloaded; None without any.
        newest: The same for the newest one.
        values: Per figure the number of usable snapshots that can be ranked by it: with a
            value or, for the price to earnings, with a loss.
        failures: Members whose last download failed.
        failure_reasons: How often each reason occurs among them, the most frequent first.
    """

    members: int
    with_figures: int
    usable: int
    due: int
    oldest: datetime | None
    newest: datetime | None
    values: dict[str, int]
    failures: list[FetchFailure]
    failure_reasons: dict[str, int]


def preset_quality(
    store: CompanyStore, sectors: Mapping[str, str], settings: Settings, moment: datetime
) -> PresetQuality:
    """Rate the quality of a preset from the stored figures.

    Args:
        store: Holds the snapshots.
        sectors: The sector of every member of the preset, by ticker.
        settings: Application settings.
        moment: Rate as of this time: what was stored on a later day (UTC) is ignored, and so
            are figures that were too old by then.
    """
    day: date = moment.astimezone(UTC).date()
    snapshots = {
        ticker: snapshot
        for ticker, snapshot in store.newest_snapshots(day).items()
        if ticker in sectors and _is_usable(snapshot, settings, moment)
    }
    figures = {
        ticker: snapshots[ticker].figures if ticker in snapshots else {} for ticker in sectors
    }
    losses = {ticker for ticker, entry in snapshots.items() if has_loss(entry.fundamentals)}
    return PresetQuality(snapshots, rate_quality(figures, sectors, settings.quality, losses))


def figures_coverage(
    store: CompanyStore, members: Sequence[str], settings: Settings, moment: datetime
) -> FiguresCoverage:
    """Summarise what is stored about the members of a preset."""
    wanted = set(members)
    snapshots = [entry for entry in store.newest_snapshots().values() if entry.ticker in wanted]
    usable = [entry for entry in snapshots if _is_usable(entry, settings, moment)]
    refresh_after = timedelta(days=settings.company.refresh_after_days)
    fresh = sum(moment - entry.fetched_at < refresh_after for entry in snapshots)
    fetched = [entry.fetched_at for entry in snapshots]
    failures = [entry for entry in store.failures().values() if entry.ticker in wanted]
    return FiguresCoverage(
        members=len(wanted),
        with_figures=len(snapshots),
        usable=len(usable),
        due=len(wanted) - fresh,
        oldest=min(fetched, default=None),
        newest=max(fetched, default=None),
        values={
            figure: sum(
                entry.figures.get(figure) is not None
                or (figure == PE_FIGURE and has_loss(entry.fundamentals))
                for entry in usable
            )
            for figure in FIGURES
        },
        failures=sorted(failures, key=lambda failure: failure.ticker),
        failure_reasons=dict(Counter(failure.reason for failure in failures).most_common()),
    )


def _is_usable(snapshot: CompanySnapshot, settings: Settings, moment: datetime) -> bool:
    return moment - snapshot.fetched_at <= timedelta(days=settings.company.max_age_days)
