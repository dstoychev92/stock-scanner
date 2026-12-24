"""The short summary of a company, cut by code from its profile. No AI model is involved."""

import re
from dataclasses import dataclass
from enum import StrEnum

from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.config import ProfileSettings, SizeClassSettings

_ELLIPSIS = "…"
# Where a sentence can end: a mark, perhaps a closing quote or bracket, and a space.
_SENTENCE_END = re.compile(r"(?P<mark>[.!?])[\"'”’)\]]*\s(?=(?P<next>\S+))")
_DOTTED = re.compile(r"(?:[A-Za-z]\.)+")  # U.S., N.V., S.p.A., and the initial in "J. Smith"
_OPENING = "\"'“‘(["
# Never the end of a sentence, because more always follows them.
_TITLES = frozenset(
    {"No.", "Nos.", "St.", "Mt.", "Ft.", "Mr.", "Mrs.", "Ms.", "Dr.", "vs.", "approx."}
)
# At the end of a sentence only if a word follows that these texts begin sentences with.
_ABBREVIATIONS = frozenset(
    {
        "Inc.", "Corp.", "Co.", "Cos.", "Ltd.", "Bros.", "Plc.", "plc.", "Intl.", "Mfg.", "Assoc.",
        "Jr.", "Sr.", "Ph.D.", "Dept.", "Univ.", "etc.", "incl.",
        "Jan.", "Feb.", "Mar.", "Apr.", "Jun.", "Jul.", "Aug.", "Sep.", "Sept.", "Oct.", "Nov.",
        "Dec.",
    }
)  # fmt: skip
_SENTENCE_STARTS = frozenset(
    {
        "The", "It", "Its", "In", "This", "These", "They", "Their", "We", "Our", "As", "At",
        "Through", "Under", "Further", "Furthermore", "Additionally", "Moreover", "Also", "Based",
        "Founded", "Headquartered", "Formerly",
    }
)  # fmt: skip


class SizeClass(StrEnum):
    """How large a company is by its market value."""

    MEGA = "mega"
    LARGE = "large"
    MID = "mid"
    SMALL = "small"
    MICRO = "micro"


SIZE_NAMES = {
    SizeClass.MEGA: "Very large company",
    SizeClass.LARGE: "Large company",
    SizeClass.MID: "Medium-sized company",
    SizeClass.SMALL: "Small company",
    SizeClass.MICRO: "Very small company",
}


class FactKind(StrEnum):
    """What the number of a fact is: an amount of US dollars or a count; `text` has none."""

    TEXT = "text"
    USD = "usd"
    COUNT = "count"


@dataclass(frozen=True)
class CompanyFact:
    """One fact about a company. `text` and `number` are both None if it is not known.

    The size has both: the name of the size class and the market value.
    """

    id: str
    name: str
    kind: FactKind
    text: str | None = None
    number: float | None = None

    @property
    def is_known(self) -> bool:
        """Whether there is anything to show."""
        return self.text is not None or self.number is not None


def company_facts(
    profile: CompanyProfile, settings: ProfileSettings, listed_sector: str | None
) -> list[CompanyFact]:
    """Return the facts beside the summary of a company, always all of them, in display order.

    Args:
        profile: The profile of the company.
        settings: The limits of the size classes.
        listed_sector: The sector in the member lists, which the ratings use. It goes before that
            of the profile, whose source divides companies in another way. None for a stock in no
            list.
    """
    size = size_class(profile.market_value, settings.size_classes)
    return [
        CompanyFact("sector", "Sector", FactKind.TEXT, text=listed_sector or profile.sector),
        CompanyFact("industry", "Industry", FactKind.TEXT, text=profile.industry),
        CompanyFact(
            "size",
            "Size by market value",
            FactKind.USD,
            text=None if size is None else SIZE_NAMES[size],
            number=profile.market_value,
        ),
        CompanyFact("country", "Country", FactKind.TEXT, text=profile.country),
        CompanyFact("employees", "Employees", FactKind.COUNT, number=profile.employees),
    ]


def size_class(market_value: float | None, limits: SizeClassSettings) -> SizeClass | None:
    """Return the size class of a market value in USD; None if the value is unknown."""
    if market_value is None:
        return None
    if market_value >= limits.mega:
        return SizeClass.MEGA
    if market_value >= limits.large:
        return SizeClass.LARGE
    if market_value >= limits.mid:
        return SizeClass.MID
    return SizeClass.SMALL if market_value >= limits.small else SizeClass.MICRO


def summary_text(description: str | None, settings: ProfileSettings) -> str | None:
    """Return the beginning of a business description; None if there is no description.

    It is as many of the first `summary_sentences` sentences as fit into `summary_max_chars`.
    If not even the first one fits, it is cut after a word and ends with an ellipsis.
    """
    text = " ".join((description or "").split())
    if not text:
        return None
    limit = settings.summary_max_chars
    sentences = split_sentences(text)[: settings.summary_sentences]
    for count in range(len(sentences), 0, -1):
        summary = " ".join(sentences[:count])
        if len(summary) <= limit:
            return summary
    return _cut(sentences[0], limit)


def split_sentences(text: str) -> list[str]:
    """Split a text with single spaces into its sentences.

    A full stop after an abbreviation such as "Inc." ends a sentence only if the next word is
    one that sentences in business descriptions begin with.
    """
    sentences = []
    start = 0
    for match in _SENTENCE_END.finditer(text):
        end = match.end("mark")
        word = text[start:end].rpartition(" ")[2]
        if _ends_sentence(word.lstrip(_OPENING), match["next"].lstrip(_OPENING)):
            sentences.append(text[start : match.end()].rstrip())
            start = match.end()
    return [*sentences, text[start:]] if start < len(text) else sentences


def _ends_sentence(word: str, following: str) -> bool:
    """Return whether a word with its mark is the last of a sentence, given the next word."""
    if word in _TITLES:
        return False
    is_abbreviation = word in _ABBREVIATIONS or _DOTTED.fullmatch(word) is not None
    # A name can have the other marks: "Yahoo! Inc."
    if is_abbreviation or not word.endswith("."):
        return following.rstrip(",") in _SENTENCE_STARTS
    # The second letter is for names such as eBay.
    return any(letter.isupper() or letter.isdigit() for letter in following[:2])


def _cut(text: str, limit: int) -> str:
    """Cut a text after a word, so that it has at most `limit` characters with the ellipsis."""
    end = limit - len(_ELLIPSIS)
    if text[end] != " ":
        space = text.rfind(" ", 0, end)
        # A single word that is too long is cut inside.
        end = space if space > 0 else end
    return text[:end].rstrip(" ,;:(-–—") + _ELLIPSIS
