"""The summary of a company and the facts beside it, cut and named by code."""

import pytest

from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.company.summary import (
    SIZE_NAMES,
    FactKind,
    SizeClass,
    company_facts,
    size_class,
    split_sentences,
    summary_text,
)
from stock_scanner.config import Settings
from tests.company_helpers import MAKER
from tests.helpers import tune


def summary(settings: Settings, description: str | None, **limits: int) -> str | None:
    return summary_text(description, tune(settings, "company.profile", **limits).company.profile)


@pytest.mark.parametrize(
    "sentences",
    [
        [
            "Apple Inc. designs smartphones.",
            "It offers iPhone.",
            "It was founded in 1976.",
        ],
        ["ASML Holding N.V. provides lithography.", "It also provides metrology."],
        ["Foo Corp. and Bar Co. Ltd. sell to U.S. and U.K. clients.", "In addition, it leases."],
        ["Banco Uno S.A. Holdings lends.", "Its unit, Eni S.p.A. Retail, trades."],
        ["The No. 1 maker is based in St. Louis, Missouri.", "It grew 3.5 percent a year."],
        ["J. P. Smith Co. Holdings was named after Dr. Jones and Mr. Brown.", "It lends."],
        ["It was renamed Acme Inc.", "The company sells tools."],
        ["It is active in the U.S.", "It has branches in Canada."],
        ["It has offices in Washington, D.C.", "Additionally, it lends."],
        ["Yahoo! Inc. runs portals.", "Yum! Brands, Inc. runs restaurants."],
        ['It runs stores under the name "Tools."', "The company also delivers."],
        ["It offers cloud (e.g. storage) services (since Jan. 2001).", "3D printers are sold too."],
        ["It runs a marketplace.", "eBay Inc. was founded in 1995."],
        ["It did so.", "Acme was founded later."],
        ["It serves whom?", "The young."],
    ],
)
def test_sentences(sentences: list[str]) -> None:
    assert split_sentences(" ".join(sentences)) == sentences


def test_the_first_two_sentences(settings: Settings) -> None:
    assert summary(settings, MAKER.description) == (
        "Maker Corp. makes tools. It sells them in the U.S. and Canada."
    )
    assert summary(settings, MAKER.description, summary_sentences=1) == "Maker Corp. makes tools."
    assert summary(settings, MAKER.description, summary_sentences=9) == MAKER.description


def test_short_and_missing_descriptions(settings: Settings) -> None:
    assert summary(settings, "It makes tools") == "It makes tools"
    assert summary(settings, "  It\n makes\t\xa0tools.\r\n\r\nIt  sells them. ") == (
        "It makes tools. It sells them."
    )
    for nothing in (None, "", " \n "):
        assert summary(settings, nothing) is None


def test_the_length_limit(settings: Settings) -> None:
    first, second = "A" * 39 + ".", "B" * 59 + "."
    both = f"{first} {second}"
    assert len(both) == 101
    assert summary(settings, both, summary_max_chars=101) == both
    # One character less, and only the first sentence is left.
    assert summary(settings, both, summary_max_chars=100) == first


def test_a_sentence_that_is_too_long_is_cut_at_a_word(settings: Settings) -> None:
    text = "It makes hammers, saws, and drills for homes."
    assert summary(settings, text, summary_max_chars=45) == text
    # The cut falls between, at the end of, and inside a word.
    assert summary(settings, text, summary_max_chars=24) == "It makes hammers, saws…"
    assert summary(settings, text, summary_max_chars=28) == "It makes hammers, saws, and…"
    assert summary(settings, text, summary_max_chars=27) == "It makes hammers, saws…"
    assert summary(settings, "x" * 50, summary_max_chars=20) == "x" * 19 + "…"
    long = "Acme Inc., together with its subsidiaries, sells " + "many different tools, " * 40
    cut = summary(settings, long)
    assert cut is not None
    assert len(cut) <= 400
    assert long.startswith(cut.removesuffix("…"))
    assert cut[-2].isalpha()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (5e12, SizeClass.MEGA),
        (200e9, SizeClass.MEGA),
        (199.9e9, SizeClass.LARGE),
        (10e9, SizeClass.LARGE),
        (9.9e9, SizeClass.MID),
        (2e9, SizeClass.MID),
        (1.9e9, SizeClass.SMALL),
        (300e6, SizeClass.SMALL),
        (299e6, SizeClass.MICRO),
        (None, None),
    ],
)
def test_size_classes(settings: Settings, value: float | None, expected: SizeClass | None) -> None:
    assert size_class(value, settings.company.profile.size_classes) == expected


def test_every_size_class_has_a_name() -> None:
    assert list(SIZE_NAMES) == list(SizeClass)


def test_facts(settings: Settings) -> None:
    rules = settings.company.profile
    facts = {fact.id: fact for fact in company_facts(MAKER, rules, None)}
    assert list(facts) == ["sector", "industry", "size", "country", "employees"]
    size = facts["size"]
    assert (size.kind, size.text, size.number) == (FactKind.USD, "Medium-sized company", 3e9)
    assert (facts["employees"].kind, facts["employees"].number) == (FactKind.COUNT, 1200)
    assert (facts["sector"].text, facts["country"].text) == ("Industrials", "United States")
    unknown = company_facts(CompanyProfile(), rules, None)
    assert [fact.name for fact in unknown] == [fact.name for fact in facts.values()]
    assert not any(fact.is_known for fact in unknown)


def test_the_sector_of_the_member_lists_goes_before_that_of_the_profile(settings: Settings) -> None:
    for profile, listed, expected in [
        (MAKER, "Tech", "Tech"),
        (MAKER, None, "Industrials"),
        (CompanyProfile(), "Tech", "Tech"),
    ]:
        facts = company_facts(profile, settings.company.profile, listed)
        assert facts[0].text == expected
        assert facts[1].text == profile.industry
