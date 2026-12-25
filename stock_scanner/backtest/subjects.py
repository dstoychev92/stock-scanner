"""What the backtest reports on, and which stock-days belong to each subject."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd

from stock_scanner.numeric import without_rounding_errors
from stock_scanner.rating import MAX_RATING
from stock_scanner.signals.definitions import SIGNALS, WARNINGS, SignalGroup
from stock_scanner.strategies import Strategy

NO_SUBJECT = -1

_KEY_SEPARATOR = "+"
_NO_GROUPS = "none"


class SubjectKind(StrEnum):
    """The sorts of subjects."""

    BASELINE = "baseline"
    BENCHMARK = "benchmark"
    SIGNAL = "signal"
    WARNING = "warning"
    GROUPS = "groups"
    BAND = "band"


@dataclass(frozen=True)
class Subject:
    """Something the backtest has statistics for.

    `key` tells the subjects of a kind apart: the id of the signal or warning sign, the groups of a
    combination (`group_key`), or the strategy and lower limit of a rating band (`band_key`).
    """

    kind: SubjectKind
    key: str


BASELINE = Subject(SubjectKind.BASELINE, "all")
BENCHMARK = Subject(SubjectKind.BENCHMARK, "all")


@dataclass(frozen=True)
class Partition:
    """Subjects of which every stock-day belongs to at most one.

    `labels` has the shape dates x tickers and holds positions in `subjects`, or
    `NO_SUBJECT`. It is not filtered by eligibility.
    """

    subjects: list[Subject]
    labels: np.ndarray


def signal_subjects() -> list[Subject]:
    """Return one subject per signal, in the order of the registry."""
    return [Subject(SubjectKind.SIGNAL, signal) for signal in SIGNALS]


def warning_subjects() -> list[Subject]:
    """Return one subject per warning sign, in the order of the registry."""
    return [Subject(SubjectKind.WARNING, sign) for sign in WARNINGS]


def group_key(groups: set[SignalGroup]) -> str:
    """Return the key of a combination of signal groups; the order does not matter."""
    return _KEY_SEPARATOR.join(group for group in SignalGroup if group in groups) or _NO_GROUPS


def groups_of(key: str) -> list[SignalGroup]:
    """Return the signal groups in a key made by `group_key`."""
    return [] if key == _NO_GROUPS else [SignalGroup(part) for part in key.split(_KEY_SEPARATOR)]


def group_subjects() -> list[Subject]:
    """Return every combination of signal groups, the empty one first.

    Bit N of a combination's position says whether group N is in it.
    """
    return [
        Subject(
            SubjectKind.GROUPS,
            group_key({group for bit, group in enumerate(SignalGroup) if code >> bit & 1}),
        )
        for code in range(2 ** len(SignalGroup))
    ]


def band_key(strategy: Strategy, lower: int) -> str:
    """Return the key of the rating band that starts at `lower`."""
    return f"{strategy}:{lower}"


def band_strategy(key: str) -> Strategy:
    """Return the strategy of the rating band with a key made by `band_key`."""
    return Strategy(key.rpartition(":")[0])


def band_limits(key: str, width: int) -> tuple[int, int]:
    """Return the lower and upper limit of the band with a key made by `band_key`."""
    lower = int(key.rpartition(":")[2])
    return lower, lower + width


def band_subjects(strategy: Strategy, width: int) -> list[Subject]:
    """Return the rating bands of one strategy, the lowest first."""
    return [
        Subject(SubjectKind.BAND, band_key(strategy, lower))
        for lower in range(0, int(MAX_RATING), width)
    ]


def baseline_partition(eligible: pd.DataFrame) -> Partition:
    """Return the baseline: every stock-day."""
    return Partition([BASELINE], np.zeros(eligible.shape, dtype=np.int8))


def sign_partitions(
    subjects: Iterable[Subject], active: Mapping[str, pd.DataFrame]
) -> list[Partition]:
    """Return one partition per sign, because several can be active on a stock-day.

    Args:
        subjects: Signals or warning signs.
        active: Boolean frames, dates x tickers, by the id of the sign.
    """
    return [
        Partition([subject], np.where(active[subject.key], 0, NO_SUBJECT).astype(np.int8))
        for subject in subjects
    ]


def group_partition(groups: Mapping[SignalGroup, pd.DataFrame]) -> Partition:
    """Return the combinations of the groups that have at least one active signal.

    Args:
        groups: Group scores; a score above zero means that a signal is active.
    """
    codes = sum(
        (groups[group].to_numpy() > 0).astype(np.int8) << bit
        for bit, group in enumerate(SignalGroup)
    )
    return Partition(group_subjects(), codes)


def band_partition(strategy: Strategy, signs: pd.DataFrame, width: int) -> Partition:
    """Return the bands of the signs part of one strategy rating.

    A band contains its lower limit but not its upper one; 100 is in the last band.
    """
    subjects = band_subjects(strategy, width)
    return Partition(subjects, _band_positions(signs.to_numpy(), width, len(subjects)))


def _band_positions(ratings: np.ndarray, width: int, count: int) -> np.ndarray:
    """Return the position of the band of each rating, `NO_SUBJECT` without a rating."""
    # Without the rounding, an average of 50 computed as 49.999999999999993 would be lower.
    bands = np.floor(without_rounding_errors(ratings) / width)
    positions = np.where(np.isnan(bands), NO_SUBJECT, np.minimum(bands, count - 1))
    return positions.astype(np.int8)


def stock_subjects(
    group_scores: Mapping[str, float],
    signs: Mapping[Strategy, float],
    signals: Iterable[str],
    band_width: int,
) -> list[Subject]:
    """Return the subjects that a rated stock belongs to on one day.

    Args:
        group_scores: Score per signal group; a score above zero means that a signal is
            active.
        signs: The signs part of the rating of each strategy.
        signals: Ids of the active signals.
        band_width: Points per rating band.

    Returns:
        The combination of groups, the band in each rating, then the active signals.
    """
    groups = {group for group in SignalGroup if group_scores[group] > 0}
    subjects = [Subject(SubjectKind.GROUPS, group_key(groups))]
    for strategy, rating in signs.items():
        bands = band_subjects(strategy, band_width)
        subjects.append(bands[_band_positions(np.array([rating]), band_width, len(bands))[0]])
    return subjects + [Subject(SubjectKind.SIGNAL, signal) for signal in signals]
