"""The quality rating: company figures as ranks among companies, 0 to 100, and their average.

50 is the median company. The rating is relative: it says how a company compares with the
others on the same day.
"""

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from stock_scanner.company.figures import (
    FIGURES,
    PE_FIGURE,
    FigureDefinition,
    FigureScope,
    ReportingPeriods,
)
from stock_scanner.config import QualitySettings
from stock_scanner.numeric import weighted_average

BEST_SCORE = 100.0
MEDIAN_SCORE = 50.0


@dataclass(frozen=True)
class FigureScore:
    """One figure of one company. A missing figure has neither a value nor a score.

    Attributes:
        value: The figure itself; None if it is missing or if `loss` is set.
        score: 0 for the worst value in the group, 100 for the best.
        scope: The companies it was ranked with. A figure that is ranked by sector shows
            the whole preset here if the sector has too few values.
        group_size: Number of companies in the group that were ranked, this one included.
        loss: Whether a price to earnings has no value because the company makes a loss. It
            is ranked all the same, behind every company with a profit.
    """

    value: float | None
    score: float | None = None
    scope: FigureScope | None = None
    group_size: int | None = None
    loss: bool = False


@dataclass(frozen=True)
class CompanyQuality:
    """The quality rating of one company and what it is made of.

    Attributes:
        rating: 0 to 100; None with fewer figures than `[quality] min_figures`, or if none
            of them has a weight.
        figures: Every figure by id, the missing ones included.
        available: Number of figures that were ranked, a loss included.
        sector_pe: Median price to earnings of the sector's companies with a profit, for
            display; None if there are fewer of them than a sector needs to be ranked.
        pe_to_sector: The company's price to earnings divided by that median.
    """

    rating: float | None
    figures: dict[str, FigureScore]
    available: int
    sector_pe: float | None
    pe_to_sector: float | None

    @property
    def total(self) -> int:
        """Number of figures that there are."""
        return len(self.figures)


@dataclass(frozen=True)
class DatedQuality:
    """A quality rating and the age of the figures behind it.

    Attributes:
        quality: The rating.
        fetched_at: When the figures were downloaded.
        periods: The newest reporting periods in them.
    """

    quality: CompanyQuality
    fetched_at: datetime
    periods: ReportingPeriods


@dataclass(frozen=True)
class QualityForScan:
    """What a scan needs to know about company quality.

    Attributes:
        current: The quality of every stock that has figures recent enough to be used.
        earlier: The quality ratings, 0 to 100, on the date that changes are measured from.
            Stocks without one are left out.
        reasons: Why the other stocks have no quality rating now, as a sentence.
    """

    current: Mapping[str, DatedQuality]
    earlier: Mapping[str, float]
    reasons: Mapping[str, str]


def rate_quality(
    figures: Mapping[str, Mapping[str, float | None]],
    sectors: Mapping[str, str],
    settings: QualitySettings,
    losses: Collection[str] = (),
) -> dict[str, CompanyQuality]:
    """Rate every company against the others.

    Args:
        figures: Per ticker the value of every figure by id; missing ones are None or left
            out. These companies are the preset that figures are ranked in.
        sectors: The sector of every ticker in `figures`.
        settings: Weights, and how many values a sector and how many figures a company
            needs. A company with too few is still ranked in the figures that it has.
        losses: Tickers whose price to earnings is missing because of a loss (`has_loss`).
    """
    # Every ticker is a row, also one without any figure.
    table = pd.DataFrame(
        [[values.get(figure) for figure in FIGURES] for values in figures.values()],
        index=list(figures),
        columns=list(FIGURES),
        dtype=float,
    )
    sector = pd.Series({ticker: sectors[ticker] for ticker in figures}, dtype=object)
    comparable = table.copy()
    comparable.loc[table.index.isin(losses), PE_FIGURE] = math.inf
    ranked = {
        definition.id: _rank(comparable[definition.id], sector, definition, settings.min_group_size)
        for definition in FIGURES.values()
    }
    medians = {
        name: float(values.median())
        for name, values in table[PE_FIGURE].dropna().groupby(sector)
        if len(values) >= settings.min_group_size
    }
    return {
        ticker: _company(
            {figure: scores[ticker] for figure, scores in ranked.items()},
            medians.get(sector[ticker]),
            settings,
        )
        for ticker in figures
    }


def scores(values: pd.Series, *, higher_is_better: bool) -> pd.Series:
    """Return the score of every value by its rank among all of them, NaN for a missing one.

    A score is 100 x (number of lower values + half the number of other equal values) /
    (number of values - 1), and 100 minus that if lower is better.
    """
    count = values.count()
    if count == 1:
        return values.where(values.isna(), MEDIAN_SCORE)
    # The average rank of equal values is 1 + the lower ones + half of the other equal ones.
    score = BEST_SCORE * (values.rank(method="average") - 1) / (count - 1)
    return score if higher_is_better else BEST_SCORE - score


def _rank(
    values: pd.Series, sector: pd.Series, definition: FigureDefinition, min_group_size: int
) -> dict[str, FigureScore]:
    """Score one figure of all companies, each in the group that its scope says.

    An infinite value stands for a loss.
    """
    better = definition.higher_is_better
    overall, total = scores(values, higher_is_better=better), int(values.count())
    result = {}
    for _, members in values.groupby(sector):
        size = int(members.count())
        if definition.scope == FigureScope.SECTOR and size >= min_group_size:
            group, scope = scores(members, higher_is_better=better), FigureScope.SECTOR
        else:
            group, scope, size = overall[members.index], FigureScope.PRESET, total
        for ticker, value in members.items():
            if pd.isna(value):
                result[ticker] = FigureScore(None)
                continue
            loss = math.isinf(value)
            result[ticker] = FigureScore(
                None if loss else float(value), float(group[ticker]), scope, size, loss
            )
    return result


def _company(
    figures: dict[str, FigureScore], sector_pe: float | None, settings: QualitySettings
) -> CompanyQuality:
    weights = settings.weights.model_dump()
    available = {name: entry.score for name, entry in figures.items() if entry.score is not None}
    counting = {name: score for name, score in available.items() if weights[name] > 0}
    is_enough = len(available) >= settings.min_figures and counting
    pe = figures[PE_FIGURE].value
    return CompanyQuality(
        rating=weighted_average(counting, weights) if is_enough else None,
        figures=figures,
        available=len(available),
        sector_pe=sector_pe,
        pe_to_sector=None if pe is None or sector_pe is None else pe / sector_pe,
    )
