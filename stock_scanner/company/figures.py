"""The company figures behind the quality rating: their registry and how they are read.

Every figure is computed from the few values of the provider's fundamentals that
`trimmed` keeps, so it can be computed again from a stored snapshot.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from stock_scanner.company.provider import Fundamentals, SeriesPoint
from stock_scanner.config import FigureSettings

# Names in Finnhub's metric document.
REVENUE_GROWTH = "revenueGrowthTTMYoy"
EARNINGS_GROWTH = "epsGrowthTTMYoy"
OPERATING_MARGIN = "operatingMarginTTM"
PE = "peTTM"
EARNINGS = "epsTTM"
FREE_CASH_FLOW = "fcfPerShareTTM"
DEBT = "totalDebtToTotalAsset"
ANNUAL_PE = "pe"
ANNUAL_EARNINGS = "eps"
ANNUAL_SALES = "salesPerShare"

# What a snapshot keeps. The last four metrics are in no figure yet; they are kept because
# the provider has no history of them.
STORED_METRICS = (
    REVENUE_GROWTH,
    EARNINGS_GROWTH,
    OPERATING_MARGIN,
    PE,
    EARNINGS,
    "revenueGrowth5Y",
    "epsGrowth5Y",
    "marketCapitalization",
    "totalDebt/totalEquityQuarterly",
)
STORED_ANNUAL = (ANNUAL_PE, ANNUAL_EARNINGS, ANNUAL_SALES)
STORED_QUARTERLY = (FREE_CASH_FLOW, DEBT)


class FigureUnit(StrEnum):
    """What the number of a figure means."""

    PERCENT = "percent"  # 5.0 is 5%
    SHARE = "share"  # 0.05 is 5%
    SIGN = "sign"  # 1, 0 or -1
    MULTIPLE = "multiple"


# What the value of a `SIGN` figure means.
SIGN_NAMES: dict[float, str] = {1.0: "positive", 0.0: "zero", -1.0: "negative"}


class FigureScope(StrEnum):
    """Which companies a figure is compared with."""

    PRESET = "preset"
    SECTOR = "sector"


SCOPE_NAMES: dict[FigureScope, str] = {
    FigureScope.PRESET: "Whole preset",
    FigureScope.SECTOR: "Sector",
}


@dataclass(frozen=True)
class FigureDefinition:
    """What a figure is called, what it means and how it is ranked."""

    id: str
    name: str
    description: str
    unit: FigureUnit
    higher_is_better: bool
    scope: FigureScope


# The figure that a company with a loss is ranked in without a value.
PE_FIGURE = "pe"

_DEFINITIONS = [
    FigureDefinition(
        "revenue_growth",
        "Revenue growth",
        "Revenue of the last four quarters against the four quarters before.",
        FigureUnit.PERCENT,
        True,
        FigureScope.PRESET,
    ),
    FigureDefinition(
        "earnings_growth",
        "Earnings growth",
        "Earnings per share of the last four quarters against the four quarters before.",
        FigureUnit.PERCENT,
        True,
        FigureScope.PRESET,
    ),
    FigureDefinition(
        "operating_margin",
        "Operating margin",
        "Operating profit as a part of revenue over the last four quarters.",
        FigureUnit.PERCENT,
        True,
        FigureScope.SECTOR,
    ),
    FigureDefinition(
        "free_cash_flow",
        "Free cash flow sign",
        "Whether the business brought in more cash than it spent over the last four quarters.",
        FigureUnit.SIGN,
        True,
        FigureScope.SECTOR,
    ),
    FigureDefinition(
        "debt",
        "Debt level",
        "Debt as a part of everything the company owns, at the end of the last quarter.",
        FigureUnit.SHARE,
        False,
        FigureScope.SECTOR,
    ),
    FigureDefinition(
        "pe",
        "Price to earnings",
        "The price divided by the earnings per share of the last four quarters. A company "
        "with a loss has no such number and ranks behind all companies with a profit.",
        FigureUnit.MULTIPLE,
        False,
        FigureScope.SECTOR,
    ),
    FigureDefinition(
        "earnings_surprise",
        "Latest earnings surprise",
        "How far the most recent quarterly earnings were above or below the estimate.",
        FigureUnit.PERCENT,
        True,
        FigureScope.PRESET,
    ),
    FigureDefinition(
        "growth_consistency",
        "Growth consistency",
        "The share of recent years in which sales per share and earnings per share increased.",
        FigureUnit.SHARE,
        True,
        FigureScope.PRESET,
    ),
    FigureDefinition(
        "valuation_history",
        "Valuation against own history",
        "Where today's price to earnings lies in the range of the company's own recent fiscal "
        "years: 0% at the lowest, 100% at the highest.",
        FigureUnit.SHARE,
        False,
        FigureScope.PRESET,
    ),
]

FIGURES: dict[str, FigureDefinition] = {entry.id: entry for entry in _DEFINITIONS}


@dataclass(frozen=True)
class ReportingPeriods:
    """The ends of the newest quarter and fiscal year in the series; None without any."""

    quarter: date | None
    fiscal_year: date | None


def trimmed(fundamentals: Fundamentals, settings: FigureSettings) -> Fundamentals:
    """Return the part of the fundamentals that is stored and that the figures need."""

    def newest(
        series: Mapping[str, Sequence[SeriesPoint]], names: Sequence[str], count: int
    ) -> dict[str, list[SeriesPoint]]:
        return {name: list(series[name][:count]) for name in names if name in series}

    return Fundamentals(
        metrics={name: fundamentals.metrics.get(name) for name in STORED_METRICS},
        annual=newest(fundamentals.annual, STORED_ANNUAL, settings.stored_years),
        quarterly=newest(fundamentals.quarterly, STORED_QUARTERLY, settings.stored_quarters),
        surprises=list(fundamentals.surprises),
    )


def reporting_periods(fundamentals: Fundamentals) -> ReportingPeriods:
    """Return the newest quarter and fiscal year for which a stored series has a value."""

    def newest(series: Mapping[str, Sequence[SeriesPoint]], names: Sequence[str]) -> date | None:
        points = [point for name in names for point in series.get(name, ())]
        return max((point.period for point in points if point.value is not None), default=None)

    return ReportingPeriods(
        quarter=newest(fundamentals.quarterly, STORED_QUARTERLY),
        fiscal_year=newest(fundamentals.annual, STORED_ANNUAL),
    )


def extract_figures(
    fundamentals: Fundamentals, settings: FigureSettings
) -> dict[str, float | None]:
    """Return the value of every figure by id; None where it cannot be computed."""
    return {figure: read(fundamentals, settings) for figure, read in _READERS.items()}


def has_loss(fundamentals: Fundamentals) -> bool:
    """Return whether the price to earnings is missing because the company makes a loss.

    Finnhub sends no `peTTM` then, only negative earnings per share.
    """
    pe, earnings = fundamentals.metrics.get(PE), fundamentals.metrics.get(EARNINGS)
    if pe is not None and pe > 0:
        return False
    return (earnings is not None and earnings < 0) or (pe is not None and pe < 0)


Reader = Callable[[Fundamentals, FigureSettings], float | None]


def _metric(name: str) -> Reader:
    return lambda fundamentals, settings: fundamentals.metrics.get(name)


def _newest_quarter(fundamentals: Fundamentals, name: str) -> float | None:
    """Return the value of the newest quarter, not an older one if that is missing."""
    points = fundamentals.quarterly.get(name)
    return points[0].value if points else None


def _free_cash_flow(fundamentals: Fundamentals, settings: FigureSettings) -> float | None:
    value = _newest_quarter(fundamentals, FREE_CASH_FLOW)
    return None if value is None else float((value > 0) - (value < 0))


def _debt(fundamentals: Fundamentals, settings: FigureSettings) -> float | None:
    return _newest_quarter(fundamentals, DEBT)


def _positive_pe(fundamentals: Fundamentals, settings: FigureSettings) -> float | None:
    value = fundamentals.metrics.get(PE)
    return value if value is not None and value > 0 else None


def _surprise(fundamentals: Fundamentals, settings: FigureSettings) -> float | None:
    return fundamentals.surprises[0].percent if fundamentals.surprises else None


def _growth_consistency(fundamentals: Fundamentals, settings: FigureSettings) -> float | None:
    """Return the share of increases among the yearly changes of both series together."""
    changes = [
        _increases(fundamentals.annual.get(name, ()), settings.growth_years)
        for name in (ANNUAL_SALES, ANNUAL_EARNINGS)
    ]
    if max(map(len, changes)) < settings.min_growth_changes:
        return None
    pooled = [increase for series in changes for increase in series]
    return sum(pooled) / len(pooled)


def _increases(points: Sequence[SeriesPoint], years: int) -> list[bool]:
    """Return for the last yearly changes whether each was an increase.

    A change needs a value in both of two neighbouring years; the others do not count.
    """
    recent = points[: years + 1]
    return [
        newer.value > older.value
        for newer, older in zip(recent, recent[1:], strict=False)
        if newer.value is not None and older.value is not None
    ]


def _valuation_history(fundamentals: Fundamentals, settings: FigureSettings) -> float | None:
    """Return the place of today's P/E in the range of the last fiscal years, 0 to 1."""
    today = _positive_pe(fundamentals, settings)
    years = fundamentals.annual.get(ANNUAL_PE, ())[: settings.valuation_years]
    past = [point.value for point in years if point.value is not None and point.value > 0]
    if today is None or len(past) < settings.min_valuation_years:
        return None
    low, high = min(past), max(past)
    if low == high:
        # No range to speak of: below, at or above the one value there is.
        return (1 + (today > low) - (today < low)) / 2
    return min(max((today - low) / (high - low), 0.0), 1.0)


_READERS: dict[str, Reader] = {
    "revenue_growth": _metric(REVENUE_GROWTH),
    "earnings_growth": _metric(EARNINGS_GROWTH),
    "operating_margin": _metric(OPERATING_MARGIN),
    "free_cash_flow": _free_cash_flow,
    "debt": _debt,
    "pe": _positive_pe,
    "earnings_surprise": _surprise,
    "growth_consistency": _growth_consistency,
    "valuation_history": _valuation_history,
}
