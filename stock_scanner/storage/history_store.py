"""The history log and the outcomes in the application's database.

Append-only: there is no method to change or delete a row, and the database refuses both. Later
knowledge goes into the table of outcomes and never into a row of the log.
"""

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from sqlite3 import Row

from stock_scanner.chance.horizons import TimeSpan
from stock_scanner.chance.score import HorizonChance
from stock_scanner.check.reaction import Reaction
from stock_scanner.check.result import CheckParts
from stock_scanner.explain.base_rate import BaseRate
from stock_scanner.explain.explanation import Explanation
from stock_scanner.history.entry import (
    Headline,
    LogEntry,
    LoggedChance,
    LoggedCheck,
    LoggedExplanation,
    LoggedLevel,
    LoggedRating,
    LogSource,
    Track,
)
from stock_scanner.history.outcomes import Outcome, OutcomeState, UnavailableReason
from stock_scanner.invalidation import InvalidationSource
from stock_scanner.storage.app_store import open_app_database
from stock_scanner.storage.sqlite import insert_rows, moment_text
from stock_scanner.strategies import RETIRED_RATINGS


class HistoryStore:
    """Adds and reads log entries and outcomes."""

    def __init__(self, path: Path) -> None:
        """Open the application's database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_app_database(path)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    # Entries

    def add_entries(self, entries: Iterable[LogEntry]) -> None:
        """Add entries to the log, all or none."""
        with self._connection as connection:
            insert_rows(connection, "history_log", [_entry_columns(entry) for entry in entries])

    def entries(self, ticker: str, before: date | None = None) -> list[LogEntry]:
        """Return the entries of a stock, those added last first.

        Args:
            ticker: Canonical ticker.
            before: Only entries of earlier scan dates than this one.
        """
        rows = self._connection.execute(
            "SELECT * FROM history_log WHERE ticker = :ticker"
            " AND (:before IS NULL OR scan_date < :before) ORDER BY scan_date DESC, id DESC",
            {"ticker": ticker, "before": before and before.isoformat()},
        )
        return [_to_entry(row) for row in rows]

    def explained_entries(self, track: Track) -> list[LogEntry]:
        """Return all entries of a track that have an explanation, in the order of the log."""
        rows = self._connection.execute(
            "SELECT * FROM history_log WHERE track = ? AND explanation IS NOT NULL ORDER BY id",
            (track,),
        )
        return [_to_entry(row) for row in rows]

    def chance_entries(self, track: Track) -> list[LogEntry]:
        """Return all entries of a track that have a chance of gain, in the order of the log.

        Without those that are there only because the user held the stock: what the user holds must
        not change how the model of the chance is judged.
        """
        rows = self._connection.execute(
            "SELECT * FROM history_log WHERE track = ? AND chance_model_id IS NOT NULL"
            " AND NOT held_only ORDER BY id",
            (track,),
        )
        return [_to_entry(row) for row in rows]

    def rated_entries(self, track: Track) -> list[LogEntry]:
        """Return all entries of a track about a rated stock, in the order of the log.

        Like `chance_entries` without those that only the user's holdings are the reason for: what
        the user holds must not change what is learned.
        """
        rows = self._connection.execute(
            "SELECT * FROM history_log WHERE track = ? AND exclusion_reasons = '[]'"
            " AND NOT held_only ORDER BY id",
            (track,),
        )
        return [_to_entry(row) for row in rows]

    def newest_entries(
        self, scan_date: date, source: LogSource, track: Track
    ) -> dict[str, LogEntry]:
        """Return the newest entry of every stock for a scan date, by ticker."""
        rows = self._connection.execute(
            "SELECT * FROM history_log WHERE id IN (SELECT MAX(id) FROM history_log"
            " WHERE scan_date = ? AND source = ? AND track = ? GROUP BY ticker) ORDER BY id",
            (scan_date.isoformat(), source, track),
        )
        return {row["ticker"]: _to_entry(row) for row in rows}

    def top_stocks_between(self, start: date, end: date, track: Track) -> list[str]:
        """Return the stocks that were top stocks on a scan date from `start` to `end`."""
        rows = self._connection.execute(
            "SELECT DISTINCT ticker FROM history_log WHERE top_group AND track = ?"
            " AND scan_date BETWEEN ? AND ? ORDER BY ticker",
            (track, start.isoformat(), end.isoformat()),
        )
        return [row["ticker"] for row in rows]

    def latest_scan_date(self, source: LogSource) -> date | None:
        """Return the newest scan date with an entry of a source; None if there is none."""
        day = self._connection.execute(
            "SELECT MAX(scan_date) FROM history_log WHERE source = ?", (source,)
        ).fetchone()[0]
        return None if day is None else date.fromisoformat(day)

    def entry_count(self) -> int:
        """Return the number of entries."""
        return self._connection.execute("SELECT COUNT(*) FROM history_log").fetchone()[0]

    # Outcomes

    def add_outcomes(self, outcomes: Iterable[Outcome]) -> None:
        """Add outcomes, all or none.

        Raises:
            sqlite3.IntegrityError: If one of them is stored already.
        """
        with self._connection as connection:
            insert_rows(
                connection, "history_outcomes", [_outcome_columns(outcome) for outcome in outcomes]
            )

    def outcomes(self, ticker: str | None = None) -> list[Outcome]:
        """Return the outcomes, of one stock or of all, in the order they were found out."""
        rows = self._connection.execute(
            "SELECT * FROM history_outcomes WHERE :ticker IS NULL OR ticker = :ticker ORDER BY id",
            {"ticker": ticker},
        )
        return [_to_outcome(row) for row in rows]

    def without_outcome(self, horizons: Sequence[int]) -> list[tuple[str, date, int]]:
        """Return ticker, scan date and horizon of what is logged and has no outcome yet."""
        return [
            (row["ticker"], date.fromisoformat(row["scan_date"]), horizon)
            for horizon in horizons
            for row in self._connection.execute(
                "SELECT DISTINCT ticker, scan_date FROM history_log l WHERE NOT EXISTS ("
                " SELECT 1 FROM history_outcomes o WHERE o.ticker = l.ticker"
                " AND o.scan_date = l.scan_date AND o.horizon = ?) ORDER BY ticker, scan_date",
                (horizon,),
            )
        ]


def _entry_columns(entry: LogEntry) -> dict[str, object]:
    level, written = entry.invalidation, entry.explanation
    return {
        "logged_at": moment_text(entry.logged_at),
        "scan_date": entry.scan_date.isoformat(),
        "ticker": entry.ticker,
        "source": entry.source,
        "track": entry.track,
        "scan_run_id": entry.run_id,
        "top_group": entry.top_group,
        "held": entry.held,
        "held_only": entry.held_only,
        "weights_version": entry.weights_version,
        "lessons_version": entry.lessons_version,
        "own_record_given": entry.own_record_given,
        "name": entry.name,
        "sector": entry.sector,
        "close": entry.close,
        "ratings": _to_json({name: asdict(rating) for name, rating in entry.ratings.items()}),
        "best_strategy": entry.best_strategy,
        "quality": entry.quality,
        "news_adjustment": entry.adjustment,
        "group_scores": _to_json(entry.group_scores),
        "signals": _to_json(entry.signals),
        "exclusion_reasons": _to_json(entry.exclusion_reasons),
        "invalidation_price": None if level is None else level.price,
        "invalidation_source": None if level is None else level.source,
        "market_score": entry.market_score,
        "headlines": _to_json([asdict(headline) for headline in entry.headlines]),
        **({} if written is None else _explanation_columns(written)),
        **({} if entry.chance is None else _chance_columns(entry.chance)),
        "warnings": None if entry.warnings is None else _to_json(entry.warnings),
        "check_parts": None if entry.check is None else entry.check.parts.model_dump_json(),
        "check_reactions": None
        if entry.check is None
        else _to_json([reaction.model_dump(mode="json") for reaction in entry.check.reactions]),
    }


def _chance_columns(chance: LoggedChance) -> dict[str, object]:
    return {
        "chance_model_id": chance.model_id,
        "chance_span": chance.span,
        "chance_horizons": _to_json([asdict(entry) for entry in chance.horizons]),
    }


def _explanation_columns(written: LoggedExplanation) -> dict[str, object]:
    return {
        "explanation_id": written.record_id,
        "provider": written.provider,
        "model": written.model,
        "answered_by": written.answered_by,
        "effort": written.effort,
        "prompt_version": written.prompt_version,
        "explanation": written.content.model_dump_json(),
        "base_rates": _to_json([asdict(rate) for rate in written.base_rates]),
    }


def _outcome_columns(outcome: Outcome) -> dict[str, object]:
    return {
        **asdict(outcome),
        "scan_date": outcome.scan_date.isoformat(),
        "target_date": outcome.target_date.isoformat(),
        "filled_at": moment_text(outcome.filled_at),
    }


def _to_json(value: object) -> str:
    """Write a value as JSON; times in it become texts."""
    return json.dumps(value, allow_nan=False, default=moment_text)


def _to_entry(row: Row) -> LogEntry:
    return LogEntry(
        logged_at=datetime.fromisoformat(row["logged_at"]),
        scan_date=date.fromisoformat(row["scan_date"]),
        ticker=row["ticker"],
        source=LogSource(row["source"]),
        track=Track(row["track"]),
        run_id=row["scan_run_id"],
        top_group=bool(row["top_group"]),
        name=row["name"],
        sector=row["sector"],
        close=row["close"],
        ratings=_to_ratings(row),
        best_strategy=row["best_strategy"],
        quality=row["quality"],
        adjustment=row["news_adjustment"],
        group_scores=json.loads(row["group_scores"]),
        signals=tuple(json.loads(row["signals"])),
        exclusion_reasons=tuple(json.loads(row["exclusion_reasons"])),
        invalidation=None
        if row["invalidation_price"] is None
        else LoggedLevel(row["invalidation_price"], InvalidationSource(row["invalidation_source"])),
        market_score=row["market_score"],
        headlines=tuple(
            Headline(**{**item, "published_at": datetime.fromisoformat(item["published_at"])})
            for item in json.loads(row["headlines"])
        ),
        explanation=None if row["explanation"] is None else _to_explanation(row),
        check=None if row["check_parts"] is None else _to_check(row),
        chance=None if row["chance_model_id"] is None else _to_chance(row),
        warnings=None if row["warnings"] is None else tuple(json.loads(row["warnings"])),
        held=bool(row["held"]),
        held_only=bool(row["held_only"]),
        weights_version=row["weights_version"],
        lessons_version=row["lessons_version"],
        own_record_given=bool(row["own_record_given"]),
        id=row["id"],
    )


def _to_ratings(row: Row) -> dict[str, LoggedRating]:
    """Return the ratings of an entry; those of an old one are retired and have own columns."""
    if row["ratings"] is not None:
        return {name: LoggedRating(**rating) for name, rating in json.loads(row["ratings"]).items()}
    return {
        name: LoggedRating(
            signs=row[f"{name}_timing"],
            base=row[f"{name}_base"],
            final=row[f"{name}_final"],
            signs_only=row["quality"] is None,
        )
        for name in RETIRED_RATINGS
        if row[f"{name}_base"] is not None
    }


def _to_explanation(row: Row) -> LoggedExplanation:
    return LoggedExplanation(
        record_id=row["explanation_id"],
        provider=row["provider"],
        model=row["model"],
        answered_by=row["answered_by"],
        effort=row["effort"],
        prompt_version=row["prompt_version"],
        content=Explanation.model_validate_json(row["explanation"]),
        base_rates=tuple(BaseRate(**rate) for rate in json.loads(row["base_rates"])),
    )


def _to_chance(row: Row) -> LoggedChance:
    span = row["chance_span"]
    return LoggedChance(
        model_id=row["chance_model_id"],
        span=None if span is None else TimeSpan(span),
        horizons=tuple(HorizonChance(**entry) for entry in json.loads(row["chance_horizons"])),
    )


def _to_check(row: Row) -> LoggedCheck:
    return LoggedCheck(
        parts=CheckParts.model_validate_json(row["check_parts"]),
        reactions=tuple(
            Reaction.model_validate(entry) for entry in json.loads(row["check_reactions"])
        ),
    )


def _to_outcome(row: Row) -> Outcome:
    return Outcome(
        ticker=row["ticker"],
        scan_date=date.fromisoformat(row["scan_date"]),
        horizon=row["horizon"],
        target_date=date.fromisoformat(row["target_date"]),
        state=OutcomeState(row["state"]),
        start_close=row["start_close"],
        end_close=row["end_close"],
        return_percent=row["return_percent"],
        reason=None if row["reason"] is None else UnavailableReason(row["reason"]),
        filled_at=datetime.fromisoformat(row["filled_at"]),
    )
