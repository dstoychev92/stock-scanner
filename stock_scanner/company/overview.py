"""What is stored about the companies of a preset: quality ratings, ages and gaps."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from stock_scanner.company.figures import FIGURES, PE_FIGURE, has_loss
from stock_scanner.company.refresh import is_due
from stock_scanner.config import Settings
from stock_scanner.quality import CompanyQuality, DatedQuality, QualityForScan, rate_quality
from stock_scanner.storage.company_store import CompanySnapshot, CompanyStore
from stock_scanner.storage.download_log import FetchFailure
from stock_scanner.texts import (
    NO_FIGURES_TEXT,
    NO_WEIGHT_TEXT,
    few_figures_text,
    old_figures_text,
)


@dataclass(frozen=True)
class PresetQuality:
    """The quality ratings of a preset.

    Attributes:
        snapshots: The snapshot of every member that has one recent enough to be used.
        ratings: The rating of every member, also of those without a snapshot.
        reasons: Why the members without a rating have none, as a sentence.
    """

    snapshots: dict[str, CompanySnapshot]
    ratings: dict[str, CompanyQuality]
    reasons: dict[str, str]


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
    return _rate(store.newest_snapshots(day), sectors, settings, moment)


def scan_quality(
    store: CompanyStore,
    sectors: Mapping[str, str],
    settings: Settings,
    moment: datetime,
    earlier: date | None,
    outside: Mapping[str, str] | None = None,
) -> QualityForScan:
    """Return the quality ratings of a scan, and those that its changes are measured from.

    On the earlier date a stock counts with its newest snapshot of that time. If it had
    none yet, its earliest one counts: figures change slowly, and without this rule every
    stock's rating would jump on the day of its first download.
    `CHANGE_TEXT` in `stock_scanner/texts.py` says so on the screens.

    Args:
        store: Holds the snapshots.
        sectors: The sector of every member of the preset, by ticker.
        settings: Application settings.
        moment: The time of the scan.
        earlier: The date that changes are measured from; None if there is none.
        outside: The sector of stocks outside the preset, by ticker. Each is ranked as if it were
            the only addition to the preset, and changes no rating of the others.
    """
    day = moment.astimezone(UTC).date()
    now, past = store.newest_snapshots(day), None
    if earlier is not None:
        past = {**store.earliest_snapshots(day), **store.newest_snapshots(earlier)}

    def rate(among: Mapping[str, str]) -> QualityForScan:
        return _for_scan(now, past, among, settings, moment, earlier)

    result = rate(sectors)
    for ticker, sector in (outside or {}).items():
        own = rate({**sectors, ticker: sector})
        result = QualityForScan(
            *(
                {**known, ticker: added[ticker]} if ticker in added else known
                for known, added in (
                    (result.current, own.current),
                    (result.earlier, own.earlier),
                    (result.reasons, own.reasons),
                )
            )
        )
    return result


def _for_scan(
    now: Mapping[str, CompanySnapshot],
    past: Mapping[str, CompanySnapshot] | None,
    sectors: Mapping[str, str],
    settings: Settings,
    moment: datetime,
    earlier: date | None,
) -> QualityForScan:
    """Rate companies among each other from the snapshots of now and of the earlier date."""
    today = _rate(now, sectors, settings, moment)
    current = {
        ticker: DatedQuality(today.ratings[ticker], snapshot.fetched_at, snapshot.periods)
        for ticker, snapshot in today.snapshots.items()
    }
    if past is None or earlier is None:
        return QualityForScan(current, {}, today.reasons)
    before = _rate(past, sectors, settings, datetime.combine(earlier, time.max, UTC))
    ratings = {ticker: entry.rating for ticker, entry in before.ratings.items()}
    return QualityForScan(
        current,
        {ticker: rating for ticker, rating in ratings.items() if rating is not None},
        today.reasons,
    )


def _rate(
    stored: Mapping[str, CompanySnapshot],
    sectors: Mapping[str, str],
    settings: Settings,
    moment: datetime,
) -> PresetQuality:
    """Rate a preset from one snapshot per stock; those too old at the moment are ignored."""
    snapshots = {
        ticker: snapshot
        for ticker, snapshot in stored.items()
        if ticker in sectors and _is_usable(snapshot, settings, moment)
    }
    figures = {
        ticker: snapshots[ticker].figures if ticker in snapshots else {} for ticker in sectors
    }
    losses = {ticker for ticker, entry in snapshots.items() if has_loss(entry.fundamentals)}
    ratings = rate_quality(figures, sectors, settings.quality, losses)
    reasons = {
        ticker: _reason(rating, stored.get(ticker), ticker in snapshots, settings)
        for ticker, rating in ratings.items()
        if rating.rating is None
    }
    return PresetQuality(snapshots, ratings, reasons)


def _reason(
    quality: CompanyQuality, snapshot: CompanySnapshot | None, is_usable: bool, settings: Settings
) -> str:
    """Return why a company has no quality rating. The only place that decides it."""
    if snapshot is None:
        return NO_FIGURES_TEXT
    if not is_usable:
        return old_figures_text(snapshot.fetched_at.date(), settings.company.max_age_days)
    needed = settings.quality.min_figures
    if quality.available < needed:
        return few_figures_text(quality.available, quality.total, needed)
    return NO_WEIGHT_TEXT


def figures_coverage(
    store: CompanyStore, members: Sequence[str], settings: Settings, moment: datetime
) -> FiguresCoverage:
    """Summarise what is stored about the members of a preset."""
    wanted = set(members)
    snapshots = [entry for entry in store.newest_snapshots().values() if entry.ticker in wanted]
    usable = [entry for entry in snapshots if _is_usable(entry, settings, moment)]
    refresh_after = settings.company.refresh_after_days
    old = sum(is_due(entry.fetched_at, refresh_after, moment) for entry in snapshots)
    fetched = [entry.fetched_at for entry in snapshots]
    failures = [entry for entry in store.failures().values() if entry.ticker in wanted]
    return FiguresCoverage(
        members=len(wanted),
        with_figures=len(snapshots),
        usable=len(usable),
        due=len(wanted) - len(snapshots) + old,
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
