import pandas as pd
import pytest

from stock_scanner.company.figures import FIGURES, FigureScope
from stock_scanner.config import QualitySettings, Settings
from stock_scanner.quality import CompanyQuality, FigureScore, rate_quality, scores


def rules(
    settings: Settings, min_group_size: int = 2, min_figures: int = 1, **weights: float
) -> QualitySettings:
    changed = settings.quality.weights.model_copy(update=weights)
    return QualitySettings(min_group_size=min_group_size, min_figures=min_figures, weights=changed)


def rate(
    settings: QualitySettings, figure: str, values: dict[str, float | None], sectors: str = ""
) -> dict[str, FigureScore]:
    """Rank one figure; `sectors` has a letter per ticker, by default the same for all."""
    names = dict(zip(values, sectors or "A" * len(values), strict=True))
    rated = rate_quality({t: {figure: v} for t, v in values.items()}, names, settings)
    return {ticker: quality.figures[figure] for ticker, quality in rated.items()}


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([1.0, 2.0, 3.0], [0, 50, 100]),
        ([3.0, 1.0, 9.0, 5.0, 7.0], [25, 0, 100, 50, 75]),
        # One lower value and one other equal value, of three others: 100 x 1.5 / 3.
        ([1.0, 2.0, 2.0, 3.0], [0, 50, 50, 100]),
        ([1.0, 1.0, 1.0, 5.0, 6.0], [25, 25, 25, 75, 100]),
        ([4.0, 4.0], [50, 50]),
        ([4.0], [50]),
        ([4.0, None, 6.0], [0, None, 100]),
        ([None, 4.0], [None, 50]),
        ([None, None], [None, None]),
    ],
)
def test_scores_by_hand(values: list, expected: list) -> None:
    series = pd.Series(values, dtype=float)
    up = scores(series, higher_is_better=True)
    assert [None if pd.isna(v) else v for v in up] == expected
    down = scores(series, higher_is_better=False)
    assert [None if pd.isna(v) else v for v in down] == [
        None if v is None else 100 - v for v in expected
    ]


def test_a_low_debt_scores_high_and_a_missing_one_not_at_all(settings: Settings) -> None:
    ranked = rate(rules(settings), "debt", {"A": 0.1, "B": 0.5, "C": None, "D": 0.3})
    assert [ranked[t].score for t in "ABCD"] == [100, 0, None, 50]
    assert ranked["C"] == FigureScore(None)
    assert ranked["A"].group_size == 3


def test_sector_figures_are_ranked_in_the_sector(settings: Settings) -> None:
    margins = {"A1": 1.0, "A2": 2.0, "A3": 3.0, "B1": 10.0, "B2": 20.0, "B3": None}
    ranked = rate(rules(settings, 3), "operating_margin", margins, "AAABBB")
    assert [ranked[t].score for t in ("A1", "A2", "A3")] == [0, 50, 100]
    assert (ranked["A1"].scope, ranked["A1"].group_size) == (FigureScope.SECTOR, 3)
    # Two values are too few: 3 of the 4 others in the whole preset are lower than B1.
    assert [ranked[t].score for t in ("B1", "B2", "B3")] == [75, 100, None]
    assert (ranked["B1"].scope, ranked["B1"].group_size) == (FigureScope.PRESET, 5)


def test_exactly_the_minimum_is_enough(settings: Settings) -> None:
    margins = {"A1": 1.0, "A2": 2.0, "B1": 10.0, "B2": 20.0}
    scopes = {
        size: rate(rules(settings, size), "operating_margin", margins, "AABB")["A1"].scope
        for size in (2, 3)
    }
    assert scopes == {2: FigureScope.SECTOR, 3: FigureScope.PRESET}


def test_other_figures_are_ranked_in_the_whole_preset(settings: Settings) -> None:
    growth = {"A1": 1.0, "A2": 2.0, "B1": 3.0}
    ranked = rate(rules(settings), "revenue_growth", growth, "AAB")
    assert [entry.score for entry in ranked.values()] == [0, 50, 100]
    assert {entry.scope for entry in ranked.values()} == {FigureScope.PRESET}


def test_the_sign_of_the_cash_flow_scores_on_its_side_of_the_middle(settings: Settings) -> None:
    signs = {"A": 1.0, "B": 1.0, "C": 1.0, "D": 0.0, "E": -1.0}
    ranked = rate(rules(settings), "free_cash_flow", signs)
    # A: two lower ones and two others that are equal, of four.
    assert [entry.score for entry in ranked.values()] == [75, 75, 75, 25, 0]


def test_a_loss_ranks_behind_every_profit(settings: Settings) -> None:
    pes = {"A": 10.0, "B": 20.0, "C": 60.0, "L1": None, "L2": None, "NONE": None}
    figures = {ticker: {"pe": pe} for ticker, pe in pes.items()}
    sectors = dict.fromkeys(pes, "Tech")
    rated = rate_quality(figures, sectors, rules(settings, 3), losses={"L1", "L2"})
    ranked = {ticker: quality.figures["pe"] for ticker, quality in rated.items()}
    # L1: all three profits are lower and one other is equal, of four: 100 - 100 x 3.5 / 4.
    assert [ranked[t].score for t in pes] == [100, 75, 50, 12.5, 12.5, None]
    assert ranked["L1"] == FigureScore(None, 12.5, FigureScope.SECTOR, 5, loss=True)
    assert ranked["A"].loss is False
    # With neither a price to earnings nor a loss it is simply missing.
    assert ranked["NONE"] == FigureScore(None)
    assert [rated[t].available for t in ("A", "L1", "NONE")] == [1, 1, 0]
    # The median is that of the profits alone.
    assert {quality.sector_pe for quality in rated.values()} == {20}
    assert (rated["C"].pe_to_sector, rated["L1"].pe_to_sector) == (3, None)


def test_losses_count_for_the_group_but_not_for_the_median(settings: Settings) -> None:
    figures = {"A": {"pe": 10.0}, "B": {"pe": 20.0}, "L": {"pe": None}}
    rated = rate_quality(figures, dict.fromkeys(figures, "Tech"), rules(settings, 3), {"L"})
    assert rated["A"].figures["pe"].scope == FigureScope.SECTOR
    assert rated["L"].figures["pe"].score == 0
    assert rated["A"].sector_pe is None


def test_the_cash_flow_sign_is_compared_within_the_sector(settings: Settings) -> None:
    signs = {"B1": -1.0, "B2": -1.0, "B3": -1.0, "B4": 1.0}  # banks
    signs |= {"I1": 1.0, "I2": 1.0, "I3": 1.0, "I4": -1.0}  # industry
    signs |= {"S1": 1.0, "S2": -1.0}  # a sector that is too small
    ranked = rate(rules(settings, 4), "free_cash_flow", signs, "BBBBIIIISS")
    # Two of the three other banks are equal; two of the three others in industry too.
    assert [ranked[t].score for t in ("B1", "B4")] == pytest.approx([100 / 3, 100])
    assert [ranked[t].score for t in ("I1", "I4")] == pytest.approx([200 / 3, 0])
    assert (ranked["B1"].scope, ranked["B1"].group_size) == (FigureScope.SECTOR, 4)
    # In the whole preset five are positive and five negative: (5 + 4 / 2) / 9 and (4 / 2) / 9.
    assert [ranked[t].score for t in ("S1", "S2")] == pytest.approx([700 / 9, 200 / 9])
    assert (ranked["S1"].scope, ranked["S1"].group_size) == (FigureScope.PRESET, 10)


COMPANIES = {
    "A": {"revenue_growth": 10.0, "debt": 0.1, "pe": 10.0},
    "B": {"revenue_growth": 20.0, "debt": 0.2, "pe": None},
    "C": {"revenue_growth": 30.0, "debt": None, "pe": 40.0},
    "D": {},
}


def rate_companies(settings: QualitySettings) -> dict[str, CompanyQuality]:
    return rate_quality(COMPANIES, dict.fromkeys(COMPANIES, "Tech"), settings)


def test_a_company_with_too_few_figures_has_no_rating(settings: Settings) -> None:
    rated = rate_companies(rules(settings, min_figures=2))
    # A has three figures and C two, exactly the minimum. B has two as well.
    assert [rated[t].available for t in "ABCD"] == [3, 2, 2, 0]
    assert [rated[t].rating is None for t in "ABCD"] == [False, False, False, True]
    stricter = rate_companies(rules(settings, min_figures=3))
    assert [stricter[t].rating is None for t in "ABCD"] == [False, True, True, True]
    # They are ranked all the same: their figures and everybody's scores stay.
    assert [stricter[t].figures for t in "ABCD"] == [rated[t].figures for t in "ABCD"]
    assert [stricter[t].available for t in "ABCD"] == [3, 2, 2, 0]
    assert stricter["A"] == rated["A"]


def test_the_rating_is_the_average_of_what_is_available(settings: Settings) -> None:
    rated = rate_companies(rules(settings))
    # Growth 0, debt 100, P/E 100; growth 50, debt 0; growth 100, P/E 0.
    assert rated["A"].rating == pytest.approx(200 / 3)
    assert (rated["B"].rating, rated["C"].rating) == (25, 50)
    assert [rated[t].available for t in "ABCD"] == [3, 2, 2, 0]
    assert rated["D"].rating is None
    assert {quality.total for quality in rated.values()} == {9}
    assert list(rated["D"].figures) == list(FIGURES)


def test_all_figures_with_unequal_weights(settings: Settings) -> None:
    low, high = dict.fromkeys(FIGURES, 1.0), dict.fromkeys(FIGURES, 2.0)
    sectors = {"L": "Tech", "H": "Tech"}
    equal = rate_quality({"L": low, "H": high}, sectors, rules(settings))
    # The higher values win in six figures and lose in debt and the two valuations.
    assert equal["H"].rating == pytest.approx(600 / 9)
    assert equal["L"].rating == pytest.approx(300 / 9)
    assert equal["H"].available == 9
    weighted = rate_quality({"L": low, "H": high}, sectors, rules(settings, debt=4.0))
    assert weighted["H"].rating == pytest.approx(600 / 12)


def test_a_figure_without_weight_does_not_count(settings: Settings) -> None:
    rated = rate_companies(rules(settings, debt=0.0, pe=0.0))
    assert [rated[t].rating for t in "ABC"] == [0, 50, 100]
    assert rated["A"].available == 3
    alone = {"A": {"debt": 0.1}, "B": {"debt": 0.2}}
    rated = rate_quality(alone, {"A": "Tech", "B": "Tech"}, rules(settings, debt=0.0))
    assert rated["A"].rating is None


def test_sector_median_for_display(settings: Settings) -> None:
    pes = {"A": 10.0, "B": 20.0, "C": 60.0, "D": None, "E": 5.0}
    figures = {ticker: {"pe": pe} for ticker, pe in pes.items()}
    sectors = {"A": "Tech", "B": "Tech", "C": "Tech", "D": "Tech", "E": "Energy"}
    rated = rate_quality(figures, sectors, rules(settings, 3))
    assert [rated[t].sector_pe for t in "ABCDE"] == [20, 20, 20, 20, None]
    assert [rated[t].pe_to_sector for t in "ABCDE"] == [0.5, 1, 3, None, None]


def test_no_company_at_all(settings: Settings) -> None:
    assert rate_quality({}, {}, settings.quality) == {}
