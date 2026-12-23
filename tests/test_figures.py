from dataclasses import replace

import pytest

from stock_scanner.company.figures import (
    FIGURES,
    FigureScope,
    extract_figures,
    has_loss,
    reporting_periods,
    trimmed,
)
from stock_scanner.company.provider import Fundamentals
from stock_scanner.config import QualityWeights, Settings
from tests.company_helpers import SOUND, quarterly, surprise, with_metrics, yearly


def figure(settings: Settings, name: str, fundamentals: Fundamentals) -> float | None:
    return extract_figures(fundamentals, settings.company.figures)[name]


def with_annual(**series: list) -> Fundamentals:
    return replace(SOUND, annual=series)


def with_quarterly(**series: list) -> Fundamentals:
    return replace(SOUND, quarterly=series)


def test_registry_weights_and_values_have_the_same_figures(settings: Settings) -> None:
    ids = ["revenue_growth", "earnings_growth", "operating_margin", "free_cash_flow", "debt"]
    ids += ["pe", "earnings_surprise", "growth_consistency", "valuation_history"]
    assert list(FIGURES) == ids
    assert list(QualityWeights.model_fields) == ids
    assert list(extract_figures(SOUND, settings.company.figures)) == ids
    by_sector = [entry.id for entry in FIGURES.values() if entry.scope == FigureScope.SECTOR]
    assert by_sector == ["operating_margin", "free_cash_flow", "debt", "pe"]
    lower = [entry.id for entry in FIGURES.values() if not entry.higher_is_better]
    assert lower == ["debt", "pe", "valuation_history"]


def test_all_figures_of_a_sound_company(settings: Settings) -> None:
    assert extract_figures(SOUND, settings.company.figures) == {
        "revenue_growth": 12.5,
        "earnings_growth": 20.0,
        "operating_margin": 30.0,
        "free_cash_flow": 1.0,
        "debt": 0.2,
        "pe": 25.0,
        "earnings_surprise": 4.0,
        "growth_consistency": 1.0,
        "valuation_history": 0.25,  # 25 in the range 20 to 40
    }


def test_nothing_known_gives_no_figure(settings: Settings) -> None:
    empty = extract_figures(Fundamentals(), settings.company.figures)
    assert set(empty.values()) == {None}
    nulls = Fundamentals(
        metrics=dict.fromkeys(SOUND.metrics),
        annual={"pe": yearly(None), "eps": [], "salesPerShare": yearly(None, None)},
        quarterly={"fcfPerShareTTM": [], "totalDebtToTotalAsset": quarterly(None)},
        surprises=[surprise(None)],
    )
    assert set(extract_figures(nulls, settings.company.figures).values()) == {None}


@pytest.mark.parametrize("value", [-52.95, 0.0])
def test_growth_and_margin_may_be_negative_or_zero(settings: Settings, value: float) -> None:
    changed = with_metrics(
        revenueGrowthTTMYoy=value, epsGrowthTTMYoy=value, operatingMarginTTM=value
    )
    for name in ("revenue_growth", "earnings_growth", "operating_margin"):
        assert figure(settings, name, changed) == value


@pytest.mark.parametrize(
    ("values", "sign"),
    [((2.5, -1.0), 1.0), ((0.0, 3.0), 0.0), ((-0.01, 3.0), -1.0), ((None, 3.0), None)],
)
def test_free_cash_flow_is_the_sign_of_the_newest_quarter(
    settings: Settings, values: tuple, sign: float | None
) -> None:
    company = with_quarterly(fcfPerShareTTM=quarterly(*values))
    assert figure(settings, "free_cash_flow", company) == sign


def test_debt_is_that_of_the_newest_quarter(settings: Settings) -> None:
    debts = with_quarterly(totalDebtToTotalAsset=quarterly(0.0, 0.4))
    assert figure(settings, "debt", debts) == 0.0
    unknown = with_quarterly(totalDebtToTotalAsset=quarterly(None, 0.4))
    assert figure(settings, "debt", unknown) is None


@pytest.mark.parametrize("pe", [None, 0.0, -8.0])
def test_without_a_positive_pe_there_is_no_valuation(settings: Settings, pe: float | None) -> None:
    assert figure(settings, "pe", with_metrics(peTTM=pe)) is None
    assert figure(settings, "valuation_history", with_metrics(peTTM=pe)) is None


@pytest.mark.parametrize(
    ("pe", "earnings", "loss"),
    [
        (None, -7.1, True),  # what Finnhub sends for a loss
        (-8.0, None, True),
        (12.0, 2.0, False),
        (12.0, -0.1, False),  # a positive P/E goes first
        (None, 2.0, False),
        (None, 0.0, False),
        (None, None, False),
    ],
)
def test_a_loss_is_negative_earnings_without_a_pe(
    settings: Settings, pe: float | None, earnings: float | None, loss: bool
) -> None:
    company = with_metrics(peTTM=pe, epsTTM=earnings)
    assert has_loss(company) is loss
    # It can still be told from what is stored.
    assert has_loss(trimmed(company, settings.company.figures)) is loss


def test_the_surprise_is_the_newest_one(settings: Settings) -> None:
    company = replace(SOUND, surprises=[surprise(-6.5), surprise(4.0)])
    assert figure(settings, "earnings_surprise", company) == -6.5
    assert figure(settings, "earnings_surprise", replace(SOUND, surprises=[])) is None


@pytest.mark.parametrize(
    ("sales", "earnings", "share"),
    [
        # Six years give five changes in each series: 3 and 2 increases.
        ((5, 4, 5, 4, 3, 3), (3, 2, 2, 2, 3, 2), 5 / 10),
        # The change from the seventh to the sixth year is too old.
        ((6, 5, 4, 3, 2, 1, 9), (), 1.0),
        # Three changes in one series are enough; the two of the other count as well.
        ((4, 3, 2, 1), (1, 2, 3), 3 / 5),
        ((3, 2, 1), (3, 2, 1), None),
        # A loss that shrinks is an increase.
        ((), (-1, -2, -3, -4), 1.0),
        # A missing year takes away the two changes next to it.
        ((6, 5, None, 3, 2, 1), (), 1.0),
        ((6, 5, None, 3, 2), (), None),
        ((), (), None),
    ],
)
def test_growth_consistency(
    settings: Settings, sales: tuple, earnings: tuple, share: float | None
) -> None:
    company = with_annual(salesPerShare=yearly(*sales), eps=yearly(*earnings))
    assert figure(settings, "growth_consistency", company) == share


@pytest.mark.parametrize(
    ("today", "past", "place"),
    [
        (30.0, (20, 30, 40), 0.5),
        (20.0, (20, 30, 40), 0.0),
        (5.0, (20, 30, 40), 0.0),
        (90.0, (20, 30, 40), 1.0),
        (15.0, (20, -5, None, 30, 10), 0.25),
        # The sixth year is too old, so only two are left.
        (15.0, (20, -5, None, -1, 10, 30), None),
        (15.0, (10, 20), None),
        (15.0, (10, 10, 10), 1.0),
        (10.0, (10, 10, 10), 0.5),
        (5.0, (10, 10, 10), 0.0),
    ],
)
def test_valuation_against_own_history(
    settings: Settings, today: float, past: tuple, place: float | None
) -> None:
    company = replace(with_metrics(peTTM=today), annual={"pe": yearly(*past)})
    assert figure(settings, "valuation_history", company) == place


def test_trimming_keeps_what_the_figures_need(settings: Settings) -> None:
    rules = settings.company.figures.model_copy(update={"stored_years": 6, "stored_quarters": 1})
    long = replace(
        SOUND,
        annual={**SOUND.annual, "eps": yearly(*range(20, 0, -1))},
        quarterly={**SOUND.quarterly, "fcfPerShareTTM": quarterly(1.0, 2.0, 3.0)},
    )
    kept = trimmed(long, rules)
    assert extract_figures(kept, rules) == extract_figures(long, rules)
    assert "somethingElse" not in kept.metrics
    assert "other" not in kept.annual
    assert len(kept.annual["eps"]) == 6
    assert len(kept.quarterly["fcfPerShareTTM"]) == 1


def test_reporting_periods_are_the_newest_ones_with_a_value() -> None:
    company = Fundamentals(
        annual={"eps": yearly(None, 1.0)}, quarterly={"fcfPerShareTTM": quarterly(1.0)}
    )
    periods = reporting_periods(company)
    assert (str(periods.quarter), str(periods.fiscal_year)) == ("2026-09-30", "2024-12-31")
    nothing = reporting_periods(Fundamentals())
    assert (nothing.quarter, nothing.fiscal_year) == (None, None)
