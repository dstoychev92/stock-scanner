"""The application's own records in SQLite. Append-only: nothing is updated or deleted.

Unlike the price cache, this file cannot be rebuilt by downloading again. `AppStore` holds
the scans and backtests; in the same file, the company data belongs to `CompanyStore`, the
company profiles to `ProfileStore`, the written explanations to `ExplanationStore`, the checks on
demand to `CheckStore`, the history log to `HistoryStore`, the models of the chance of gain to
`ChanceStore`, the tests of the plans to `PlanStore` and what was learned to `LearningStore`.
"""

import json
import sqlite3
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime
from pathlib import Path
from typing import Any

from stock_scanner.backtest.result import BacktestDefinition, BacktestResult, Regime, Statistic
from stock_scanner.backtest.stats import Summary
from stock_scanner.backtest.subjects import Subject, SubjectKind
from stock_scanner.chance.horizons import TimeSpan
from stock_scanner.chance.score import HorizonChance, StockChance
from stock_scanner.company.figures import FigureScope, ReportingPeriods
from stock_scanner.market_conditions import MarketDay
from stock_scanner.quality import CompanyQuality, DatedQuality, FigureScore
from stock_scanner.scan import (
    ExcludedStock,
    NextEarnings,
    ScanCounts,
    ScanResult,
    ScanRow,
    StockRating,
    Unranked,
)
from stock_scanner.storage.sqlite import insert_rows, open_database
from stock_scanner.strategies import Strategy
from stock_scanner.texts import (
    NO_BACKTEST_YET_TEXT,
    NO_SCAN_TEXT,
    OLD_BACKTEST_TEXT,
    OLD_SCAN_TEXT,
    old_backtest_text,
    old_scan_text,
)

# The rules for changing these steps are in `open_database`.
_MIGRATIONS = [
    """
CREATE TABLE scan_runs (
    id INTEGER PRIMARY KEY,
    scan_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    preset TEXT NOT NULL,
    members INTEGER NOT NULL,
    eligible INTEGER NOT NULL,
    excluded_by_reason TEXT NOT NULL,
    market TEXT NOT NULL,
    change_sessions INTEGER NOT NULL
);

CREATE INDEX scan_runs_by_date ON scan_runs (scan_date);

CREATE TABLE scan_results (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES scan_runs (id),
    ticker TEXT NOT NULL,
    name TEXT NOT NULL,
    sector TEXT NOT NULL,
    close REAL,
    eligible INTEGER NOT NULL,
    exclusion_reasons TEXT NOT NULL,
    all_groups_timing REAL,
    all_groups_buy REAL,
    all_groups_timing_only INTEGER,
    all_groups_timing_change REAL,
    all_groups_buy_change REAL,
    best_entry_timing REAL,
    best_entry_buy REAL,
    best_entry_timing_only INTEGER,
    best_entry_timing_change REAL,
    best_entry_buy_change REAL,
    group_scores TEXT,
    signals TEXT,
    details TEXT,
    UNIQUE (run_id, ticker)
);
""",
    # The parts of the timing ratings. Rows stored before this step have none.
    """
ALTER TABLE scan_results ADD COLUMN all_groups_contributions TEXT;
ALTER TABLE scan_results ADD COLUMN all_groups_entry_group TEXT;
ALTER TABLE scan_results ADD COLUMN best_entry_contributions TEXT;
ALTER TABLE scan_results ADD COLUMN best_entry_entry_group TEXT;
""",
    # Backtests. Returns, drops and shares are fractions; NULL without any case.
    """
CREATE TABLE backtest_runs (
    id INTEGER PRIMARY KEY,
    as_of_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    preset TEXT NOT NULL,
    horizons TEXT NOT NULL,
    band_width INTEGER NOT NULL,
    min_cases INTEGER NOT NULL,
    market_threshold REAL NOT NULL,
    benchmark TEXT NOT NULL
);

CREATE INDEX backtest_runs_by_date ON backtest_runs (as_of_date);

CREATE TABLE backtest_statistics (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES backtest_runs (id),
    subject_kind TEXT NOT NULL,
    subject_key TEXT NOT NULL,
    horizon INTEGER NOT NULL,
    regime TEXT NOT NULL,
    cases INTEGER NOT NULL,
    stocks INTEGER NOT NULL,
    mean_return REAL,
    median_return REAL,
    positive_share REAL,
    mean_drop REAL,
    benchmark_mean_return REAL,
    enough_cases INTEGER NOT NULL,
    UNIQUE (run_id, subject_kind, subject_key, horizon, regime)
);
""",
    # The comparison with the benchmark per case. Rows stored before this step have none.
    """
ALTER TABLE backtest_statistics ADD COLUMN mean_excess_return REAL;
ALTER TABLE backtest_statistics ADD COLUMN beat_benchmark_share REAL;
""",
    # Company data (`CompanyStore`). A snapshot is what one download returned; the periods
    # are the newest ones in it. `fundamentals` holds the values that `figures` came from.
    # An earnings fetch without a ticker was for the whole market.
    """
CREATE TABLE company_snapshots (
    id INTEGER PRIMARY KEY,
    ticker TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    latest_quarter TEXT,
    latest_fiscal_year TEXT,
    figures TEXT NOT NULL,
    fundamentals TEXT NOT NULL
);

CREATE INDEX company_snapshots_by_ticker ON company_snapshots (ticker, fetched_at);

CREATE TABLE company_fetch_failures (
    id INTEGER PRIMARY KEY,
    ticker TEXT NOT NULL,
    failed_at TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE INDEX company_fetch_failures_by_ticker ON company_fetch_failures (ticker, failed_at);

CREATE TABLE earnings_fetches (
    id INTEGER PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    ticker TEXT,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL
);

CREATE TABLE earnings_dates (
    id INTEGER PRIMARY KEY,
    fetch_id INTEGER NOT NULL REFERENCES earnings_fetches (id),
    ticker TEXT NOT NULL,
    date TEXT NOT NULL,
    hour TEXT,
    quarter INTEGER,
    year INTEGER,
    eps_estimate REAL,
    revenue_estimate REAL
);

CREATE INDEX earnings_dates_by_ticker ON earnings_dates (ticker, date);

CREATE TABLE company_news (
    id INTEGER PRIMARY KEY,
    ticker TEXT NOT NULL,
    provider_id INTEGER NOT NULL,
    published_at TEXT NOT NULL,
    headline TEXT NOT NULL,
    source TEXT NOT NULL,
    summary TEXT NOT NULL,
    url TEXT NOT NULL,
    category TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    UNIQUE (ticker, provider_id)
);

CREATE INDEX company_news_by_date ON company_news (ticker, published_at);
""",
    # The parts of the buy ratings, company quality and the next earnings report. Rows
    # stored before this step have none: their ratings are timing-only.
    """
ALTER TABLE scan_results ADD COLUMN all_groups_timing_points REAL;
ALTER TABLE scan_results ADD COLUMN all_groups_quality_points REAL;
ALTER TABLE scan_results ADD COLUMN best_entry_timing_points REAL;
ALTER TABLE scan_results ADD COLUMN best_entry_quality_points REAL;
ALTER TABLE scan_results ADD COLUMN quality TEXT;
ALTER TABLE scan_results ADD COLUMN earnings TEXT;
ALTER TABLE scan_results ADD COLUMN timing_only_reason TEXT;
""",
    # Written explanations (`ExplanationStore`), one row per stock and try. A row has either
    # an explanation or the reason why there is none. `input` is what the model was given.
    """
CREATE TABLE explanations (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    scan_date TEXT NOT NULL,
    ticker TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    effort TEXT NOT NULL,
    answered_by TEXT,
    prompt_version TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    input TEXT NOT NULL,
    explanation TEXT,
    failure TEXT,
    attempts INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    CHECK ((explanation IS NULL) <> (failure IS NULL))
);

CREATE INDEX explanations_by_stock ON explanations (ticker, scan_date);
""",
    """
CREATE INDEX explanations_by_scan ON explanations (scan_date);
""",
    # The history log and what happened afterwards (`HistoryStore`). The triggers refuse every
    # change. Those on INSERT are for INSERT OR REPLACE, which would delete a row unnoticed.
    """
CREATE TABLE history_log (
    id INTEGER PRIMARY KEY,
    logged_at TEXT NOT NULL,
    scan_date TEXT NOT NULL,
    ticker TEXT NOT NULL,
    source TEXT NOT NULL,
    track TEXT NOT NULL,
    scan_run_id INTEGER REFERENCES scan_runs (id),
    top_group INTEGER NOT NULL,
    name TEXT NOT NULL,
    sector TEXT NOT NULL,
    close REAL,
    all_groups_timing REAL,
    all_groups_base REAL,
    all_groups_final REAL,
    best_entry_timing REAL,
    best_entry_base REAL,
    best_entry_final REAL,
    quality REAL,
    news_adjustment INTEGER,
    group_scores TEXT NOT NULL,
    signals TEXT NOT NULL,
    exclusion_reasons TEXT NOT NULL,
    invalidation_price REAL,
    invalidation_source TEXT,
    market_score REAL,
    headlines TEXT NOT NULL,
    explanation_id INTEGER REFERENCES explanations (id),
    provider TEXT,
    model TEXT,
    answered_by TEXT,
    effort TEXT,
    prompt_version TEXT,
    explanation TEXT,
    base_rates TEXT,
    CHECK ((explanation IS NULL) = (explanation_id IS NULL)),
    CHECK ((explanation IS NULL) = (base_rates IS NULL)),
    CHECK ((explanation IS NULL) = (news_adjustment IS NULL))
);

CREATE INDEX history_log_by_stock ON history_log (ticker, scan_date);
CREATE INDEX history_log_by_date ON history_log (scan_date);

CREATE TRIGGER history_log_no_update BEFORE UPDATE ON history_log
BEGIN SELECT RAISE(ABORT, 'the history log is append-only'); END;

CREATE TRIGGER history_log_no_delete BEFORE DELETE ON history_log
BEGIN SELECT RAISE(ABORT, 'the history log is append-only'); END;

CREATE TRIGGER history_log_no_replace BEFORE INSERT ON history_log
WHEN EXISTS (SELECT 1 FROM history_log WHERE id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'the history log is append-only'); END;

CREATE TABLE history_outcomes (
    id INTEGER PRIMARY KEY,
    ticker TEXT NOT NULL,
    scan_date TEXT NOT NULL,
    horizon INTEGER NOT NULL,
    target_date TEXT NOT NULL,
    state TEXT NOT NULL,
    start_close REAL,
    end_close REAL,
    return_percent REAL,
    reason TEXT,
    filled_at TEXT NOT NULL,
    UNIQUE (ticker, scan_date, horizon),
    CHECK ((return_percent IS NULL) <> (reason IS NULL))
);

CREATE TRIGGER history_outcomes_no_update BEFORE UPDATE ON history_outcomes
BEGIN SELECT RAISE(ABORT, 'outcomes are append-only'); END;

CREATE TRIGGER history_outcomes_no_delete BEFORE DELETE ON history_outcomes
BEGIN SELECT RAISE(ABORT, 'outcomes are append-only'); END;

CREATE TRIGGER history_outcomes_no_replace BEFORE INSERT ON history_outcomes
WHEN EXISTS (
    SELECT 1 FROM history_outcomes WHERE id = NEW.id
        OR (ticker = NEW.ticker AND scan_date = NEW.scan_date AND horizon = NEW.horizon)
)
BEGIN SELECT RAISE(ABORT, 'outcomes are append-only'); END;
""",
    # Checks on demand (`CheckStore`), and their entries in the history log. `result` is what code
    # found out, `answer` what was written about it. No model is asked about a stock without a
    # rating: such a row has only a result. In a log entry of a check, `explanation_id` is the
    # number of a row in `checks`: the column cannot stay empty beside an explanation, and
    # changing that would mean writing every old row of the log again.
    """
CREATE TABLE checks (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    as_of TEXT NOT NULL,
    ticker TEXT NOT NULL,
    result TEXT NOT NULL,
    provider TEXT,
    model TEXT,
    effort TEXT,
    answered_by TEXT,
    prompt_version TEXT,
    fingerprint TEXT,
    input TEXT,
    answer TEXT,
    failure TEXT,
    attempts INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    CHECK (answer IS NULL OR failure IS NULL),
    CHECK ((provider IS NULL) = (answer IS NULL AND failure IS NULL)),
    CHECK ((provider IS NULL) = (fingerprint IS NULL)),
    CHECK ((provider IS NULL) = (input IS NULL))
);

CREATE INDEX checks_by_stock ON checks (ticker, id);

CREATE TRIGGER checks_no_update BEFORE UPDATE ON checks
BEGIN SELECT RAISE(ABORT, 'checks are append-only'); END;

CREATE TRIGGER checks_no_delete BEFORE DELETE ON checks
BEGIN SELECT RAISE(ABORT, 'checks are append-only'); END;

CREATE TRIGGER checks_no_replace BEFORE INSERT ON checks
WHEN EXISTS (SELECT 1 FROM checks WHERE id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'checks are append-only'); END;

ALTER TABLE history_log ADD COLUMN check_parts TEXT;
ALTER TABLE history_log ADD COLUMN check_reactions TEXT;
""",
    # Company profiles (`ProfileStore`): what one download returned. Every part can be missing.
    """
CREATE TABLE company_profiles (
    id INTEGER PRIMARY KEY,
    ticker TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    name TEXT,
    description TEXT,
    sector TEXT,
    industry TEXT,
    country TEXT,
    employees INTEGER,
    market_value REAL,
    website TEXT
);

CREATE INDEX company_profiles_by_ticker ON company_profiles (ticker, fetched_at);

CREATE TABLE company_profile_failures (
    id INTEGER PRIMARY KEY,
    ticker TEXT NOT NULL,
    failed_at TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE INDEX company_profile_failures_by_ticker ON company_profile_failures (ticker, failed_at);
""",
    # The chance of gain: the fitted models (`ChanceStore`), what a scan says with one, and what
    # the history log keeps of it. Rows stored before this step have none.
    """
CREATE TABLE chance_models (
    id INTEGER PRIMARY KEY,
    fitted_at TEXT NOT NULL,
    as_of TEXT NOT NULL,
    preset TEXT NOT NULL,
    version TEXT NOT NULL,
    document TEXT NOT NULL
);

CREATE TRIGGER chance_models_no_update BEFORE UPDATE ON chance_models
BEGIN SELECT RAISE(ABORT, 'the models are append-only'); END;

CREATE TRIGGER chance_models_no_delete BEFORE DELETE ON chance_models
BEGIN SELECT RAISE(ABORT, 'the models are append-only'); END;

CREATE TRIGGER chance_models_no_replace BEFORE INSERT ON chance_models
WHEN EXISTS (SELECT 1 FROM chance_models WHERE id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'the models are append-only'); END;

ALTER TABLE scan_results ADD COLUMN chance TEXT;

ALTER TABLE history_log ADD COLUMN chance_model_id INTEGER REFERENCES chance_models (id);
ALTER TABLE history_log ADD COLUMN chance_span TEXT;
ALTER TABLE history_log ADD COLUMN chance_horizons TEXT;
""",
    # The strategy ratings, in place of the two ratings before them, whose columns stay for the
    # rows that have them. `ratings` holds one document by strategy: what a rating is made of
    # depends on the settings, so it does not fit into columns. A scan without `min_rating` and a
    # backtest without `check_horizons` were stored before this step.
    """
ALTER TABLE scan_runs ADD COLUMN min_rating REAL;
ALTER TABLE scan_results ADD COLUMN ratings TEXT;
ALTER TABLE scan_results ADD COLUMN best_strategy TEXT;

ALTER TABLE backtest_runs ADD COLUMN check_horizons TEXT;

ALTER TABLE history_log ADD COLUMN ratings TEXT;
ALTER TABLE history_log ADD COLUMN best_strategy TEXT;
""",
    # The test of the plans of each strategy (`PlanStore`), stored with a backtest. Backtests from
    # before this step have none. `document` holds the whole result.
    """
CREATE TABLE plan_tests (
    id INTEGER PRIMARY KEY,
    backtest_run_id INTEGER NOT NULL REFERENCES backtest_runs (id),
    strategy TEXT NOT NULL,
    document TEXT NOT NULL,
    UNIQUE (backtest_run_id, strategy)
);

CREATE TRIGGER plan_tests_no_update BEFORE UPDATE ON plan_tests
BEGIN SELECT RAISE(ABORT, 'the tests of the plans are append-only'); END;

CREATE TRIGGER plan_tests_no_delete BEFORE DELETE ON plan_tests
BEGIN SELECT RAISE(ABORT, 'the tests of the plans are append-only'); END;

CREATE TRIGGER plan_tests_no_replace BEFORE INSERT ON plan_tests
WHEN EXISTS (
    SELECT 1 FROM plan_tests WHERE id = NEW.id
        OR (backtest_run_id = NEW.backtest_run_id AND strategy = NEW.strategy)
)
BEGIN SELECT RAISE(ABORT, 'the tests of the plans are append-only'); END;
""",
    # The active warning signs. Rows stored before this step have none, which means "not known".
    """
ALTER TABLE scan_results ADD COLUMN warnings TEXT;
ALTER TABLE history_log ADD COLUMN warnings TEXT;
""",
    # Stocks that are in a scan because the user holds them. A rated one (`eligible`) that is
    # outside the scanned list, or has exclusion reasons, has no rank. `held` says that a log entry
    # was about a held stock, `held_only` that nothing else was a reason to log it. Rows stored
    # before this step have none of them.
    """
ALTER TABLE scan_results ADD COLUMN outside_list INTEGER NOT NULL DEFAULT 0;
ALTER TABLE history_log ADD COLUMN held INTEGER NOT NULL DEFAULT 0;
ALTER TABLE history_log ADD COLUMN held_only INTEGER NOT NULL DEFAULT 0;
""",
    # Learning from results (`LearningStore`). Reviews, proposals and decisions are only ever added.
    # `fewest_cases` is the smaller number of cases that a proposal rests on. That nothing from
    # fewer than 20 cases, and no sample, can be approved is a rule of the application, so the
    # database enforces it too, whatever code or person writes here. A version of the weights holds
    # all weights that differ from the settings file, a version of the lessons all lessons.
    # Version 0 of both is the state without any and has no row. `lesson_answers` are the
    # requests to a model.
    # The rows of scans, backtests and the log from before this step used version 0 of everything.
    """
CREATE TABLE learning_reviews (
    id INTEGER PRIMARY KEY,
    reviewed_at TEXT NOT NULL,
    document TEXT NOT NULL
);

CREATE TABLE learning_proposals (
    id INTEGER PRIMARY KEY,
    review_id INTEGER NOT NULL REFERENCES learning_reviews (id),
    kind TEXT NOT NULL,
    actionable INTEGER NOT NULL,
    is_sample INTEGER NOT NULL,
    fewest_cases INTEGER NOT NULL,
    document TEXT NOT NULL,
    CHECK (NOT actionable OR (fewest_cases >= 20 AND NOT is_sample))
);

CREATE TABLE learning_decisions (
    id INTEGER PRIMARY KEY,
    proposal_id INTEGER NOT NULL UNIQUE REFERENCES learning_proposals (id),
    decided_at TEXT NOT NULL,
    decision TEXT NOT NULL,
    review_id INTEGER REFERENCES learning_reviews (id)
);

CREATE TABLE weight_versions (
    version INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    action TEXT NOT NULL,
    proposal_id INTEGER NOT NULL REFERENCES learning_proposals (id),
    undoes INTEGER UNIQUE REFERENCES weight_versions (version),
    strategy TEXT NOT NULL,
    part TEXT NOT NULL,
    old_weight REAL NOT NULL,
    new_weight REAL NOT NULL,
    weights TEXT NOT NULL
);

CREATE TABLE lesson_versions (
    version INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    action TEXT NOT NULL,
    proposal_id INTEGER NOT NULL REFERENCES learning_proposals (id),
    lessons TEXT NOT NULL
);

CREATE TABLE lesson_answers (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    effort TEXT NOT NULL,
    answered_by TEXT,
    prompt_version TEXT NOT NULL,
    input TEXT NOT NULL,
    answer TEXT,
    failure TEXT,
    attempts INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    CHECK ((answer IS NULL) <> (failure IS NULL))
);

CREATE TRIGGER learning_decisions_only_actionable BEFORE INSERT ON learning_decisions
WHEN NEW.decision = 'approved' AND NOT EXISTS (
    SELECT 1 FROM learning_proposals WHERE id = NEW.proposal_id AND actionable
)
BEGIN SELECT RAISE(ABORT, 'this proposal cannot be approved'); END;

CREATE TRIGGER weight_versions_only_approved BEFORE INSERT ON weight_versions
WHEN NOT EXISTS (
    SELECT 1 FROM learning_decisions
    WHERE proposal_id = NEW.proposal_id AND decision = 'approved'
)
BEGIN SELECT RAISE(ABORT, 'a weight changes only with an approved proposal'); END;

CREATE TRIGGER lesson_versions_only_approved BEFORE INSERT ON lesson_versions
WHEN NOT EXISTS (
    SELECT 1 FROM learning_decisions
    WHERE proposal_id = NEW.proposal_id AND decision = 'approved'
)
BEGIN SELECT RAISE(ABORT, 'a lesson counts only with an approved proposal'); END;
"""
    + "".join(
        f"""
CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table}
BEGIN SELECT RAISE(ABORT, 'what was learned is append-only'); END;

CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table}
BEGIN SELECT RAISE(ABORT, 'what was learned is append-only'); END;

CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table}
WHEN EXISTS (SELECT 1 FROM {table} WHERE {key} = NEW.{key})
BEGIN SELECT RAISE(ABORT, 'what was learned is append-only'); END;
"""
        for table, key in (
            ("learning_reviews", "id"),
            ("learning_proposals", "id"),
            ("learning_decisions", "id"),
            ("weight_versions", "version"),
            ("lesson_versions", "version"),
            ("lesson_answers", "id"),
        )
    )
    + """
ALTER TABLE scan_runs ADD COLUMN weights_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE backtest_runs ADD COLUMN weights_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE history_log ADD COLUMN weights_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE history_log ADD COLUMN lessons_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE history_log ADD COLUMN own_record_given INTEGER NOT NULL DEFAULT 0;
""",
]


def open_app_database(path: Path) -> sqlite3.Connection:
    """Open the file that all stores of the application's records share.

    Raises:
        DatabaseVersionError: If the file is newer than this code.
    """
    return open_database(path, _MIGRATIONS)


@dataclass(frozen=True)
class ScanRun:
    """One stored scan without its stocks. `min_rating` is None if it has no strategy ratings."""

    id: int
    scan_date: date
    created_at: datetime
    preset: str
    counts: ScanCounts
    market: MarketDay
    change_sessions: int
    min_rating: float | None
    weights_version: int


@dataclass(frozen=True)
class BacktestRun:
    """One stored backtest without its statistics."""

    id: int
    as_of: date
    created_at: datetime


@dataclass(frozen=True)
class ScannedDay:
    """What the newest scan of a date had about the market and about one stock.

    Attributes:
        scan_date: The date.
        market_score: The market conditions number; None if it was not known.
        ratings: The rating of the stock by strategy, without the news; empty if it had none.
        warnings: Its active warning signs; None if they were not known.
    """

    scan_date: date
    market_score: float | None
    ratings: dict[Strategy, float]
    warnings: tuple[str, ...] | None


class AppStore:
    """Adds and reads the application's records.

    Scans and backtests from before the strategy ratings stay in the file, but nothing here returns
    them except `scan_runs`: without the ratings there is nothing to show. `has_old_scan` and
    `has_old_backtest` tell them from a file that never had any.
    """

    def __init__(self, path: Path) -> None:
        """Open the database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_app_database(path)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    def save_scan(self, result: ScanResult) -> int:
        """Add a scan as a new run, also if its date was scanned before. Returns the run id."""
        run = {
            "scan_date": result.scan_date.isoformat(),
            "created_at": result.created_at.isoformat(),
            "preset": result.preset,
            "members": result.counts.members,
            "eligible": result.counts.eligible,
            "excluded_by_reason": _to_json(result.counts.excluded_by_reason),
            "market": _to_json(asdict(result.market)),
            "change_sessions": result.change_sessions,
            "min_rating": result.min_rating,
            "weights_version": result.weights_version,
        }
        with self._connection as connection:
            run_id = int(insert_rows(connection, "scan_runs", [run]) or 0)
            insert_rows(
                connection,
                "scan_results",
                [
                    {"run_id": run_id, **columns}
                    for columns in (
                        *map(_row_columns, result.rated),
                        *map(_excluded_columns, result.excluded),
                    )
                ],
            )
        return run_id

    def scan_runs(self) -> list[ScanRun]:
        """Return all runs, oldest first."""
        rows = self._connection.execute("SELECT * FROM scan_runs ORDER BY id")
        return [_to_run(row) for row in rows]

    def find_run(self, scan_date: date | None = None) -> ScanRun | None:
        """Return the newest run, of a date or of all, without its stocks; None if none is."""
        row = self._connection.execute(
            "SELECT * FROM scan_runs WHERE min_rating IS NOT NULL"
            " AND (:day IS NULL OR scan_date = :day) ORDER BY id DESC LIMIT 1",
            {"day": scan_date.isoformat() if scan_date else None},
        ).fetchone()
        return None if row is None else _to_run(row)

    def has_old_scan(self, scan_date: date | None = None) -> bool:
        """Return whether a scan, of a date or of any, is from before the strategy ratings."""
        return self._has_old("scan_runs", "min_rating", "scan_date", scan_date)

    def has_old_backtest(self, as_of: date | None = None) -> bool:
        """Return whether a backtest, of a date or of any, is from before the strategy ratings."""
        return self._has_old("backtest_runs", "check_horizons", "as_of_date", as_of)

    def _has_old(self, table: str, column: str, day_column: str, day: date | None) -> bool:
        row = self._connection.execute(
            f"SELECT 1 FROM {table} WHERE {column} IS NULL"
            f" AND (:day IS NULL OR {day_column} = :day) LIMIT 1",
            {"day": day.isoformat() if day else None},
        ).fetchone()
        return row is not None

    def has_stock(self, run_id: int, ticker: str) -> bool:
        """Return whether a stock is in a run, rated or excluded."""
        return self.is_rated(run_id, ticker) is not None

    def is_rated(self, run_id: int, ticker: str) -> bool | None:
        """Return whether a stock of a run is rated and not excluded; None if it is not in it."""
        row = self._connection.execute(
            "SELECT eligible FROM scan_results WHERE run_id = ? AND ticker = ?", (run_id, ticker)
        ).fetchone()
        return None if row is None else bool(row["eligible"])

    def passes_filters(self, run_id: int, ticker: str) -> bool:
        """Return whether a stock of a run passes the universe filters. Not all rated ones do."""
        row = self._connection.execute(
            "SELECT exclusion_reasons FROM scan_results WHERE run_id = ? AND ticker = ?",
            (run_id, ticker),
        ).fetchone()
        return row is not None and not json.loads(row["exclusion_reasons"])

    def stock(self, run_id: int, ticker: str) -> ScanRow | ExcludedStock | None:
        """Return one stock of a run, without its chance of gain; None if it is not in the run."""
        row = self._connection.execute(
            "SELECT * FROM scan_results WHERE run_id = ? AND ticker = ?", (run_id, ticker)
        ).fetchone()
        if row is None:
            return None
        return _to_scan_row(row, with_chance=False) if row["eligible"] else _to_excluded(row)

    def stock_ratings(self, run_id: int, ticker: str) -> dict[str, StockRating]:
        """Return the strategy ratings of a stock in a run, without the others; empty if none."""
        row = self._connection.execute(
            "SELECT ratings FROM scan_results WHERE run_id = ? AND ticker = ?", (run_id, ticker)
        ).fetchone()
        return {} if row is None or row["ratings"] is None else _to_ratings(row["ratings"])

    def scanned_days(self, ticker: str | None, since: date | None = None) -> list[ScannedDay]:
        """Return what the newest scan of each date had about a stock, the newest date first.

        Args:
            ticker: The stock; None for the market alone.
            since: The first date; all if omitted.
        """
        rows = self._connection.execute(
            "SELECT r.scan_date, json_extract(r.market, '$.score') AS score, s.ratings, s.warnings"
            " FROM scan_runs r LEFT JOIN scan_results s ON s.run_id = r.id AND s.ticker = :ticker"
            " WHERE r.id IN (SELECT MAX(id) FROM scan_runs WHERE min_rating IS NOT NULL"
            " AND (:since IS NULL OR scan_date >= :since) GROUP BY scan_date)"
            " ORDER BY r.scan_date DESC",
            {"ticker": ticker, "since": since and since.isoformat()},
        )
        return [
            ScannedDay(
                scan_date=date.fromisoformat(row["scan_date"]),
                market_score=row["score"],
                ratings={
                    Strategy(name): rating.rating
                    for name, rating in _to_ratings(row["ratings"] or "{}").items()
                },
                warnings=None if row["warnings"] is None else tuple(json.loads(row["warnings"])),
            )
            for row in rows
        ]

    def stock_chance(self, run_id: int, ticker: str) -> StockChance | None:
        """Return the chance of gain of a stock in a run; None if it has none."""
        row = self._connection.execute(
            "SELECT chance FROM scan_results WHERE run_id = ? AND ticker = ?", (run_id, ticker)
        ).fetchone()
        return None if row is None or row["chance"] is None else _to_chance(json.loads(row[0]))

    def latest_scan(self, *, with_chances: bool = True) -> ScanResult | None:
        """Return the scan that was added last; None if there is none.

        Without the chances of gain, which only `stock_chance` and the log need, it loads faster.
        """
        return self._load(self.find_run(), with_chances=with_chances)

    def scan_for_date(self, scan_date: date, *, with_chances: bool = True) -> ScanResult | None:
        """Return the newest scan of a date, like `latest_scan`; None if there is none."""
        return self._load(self.find_run(scan_date), with_chances=with_chances)

    def save_backtest(self, result: BacktestResult) -> int:
        """Add a backtest as a new run, also if its date has one. Returns the run id."""
        definition = result.definition
        run = {
            "as_of_date": result.as_of.isoformat(),
            "created_at": result.created_at.isoformat(),
            "preset": result.preset,
            **asdict(definition),
            "horizons": _to_json(definition.horizons),
            "check_horizons": _to_json(definition.check_horizons),
        }
        with self._connection as connection:
            run_id = int(insert_rows(connection, "backtest_runs", [run]) or 0)
            insert_rows(
                connection,
                "backtest_statistics",
                [
                    {"run_id": run_id, **_statistic_columns(statistic)}
                    for statistic in result.statistics
                ],
            )
        return run_id

    def latest_backtest(self) -> BacktestResult | None:
        """Return the backtest that was added last; None if there is none."""
        run = self._backtest_run(None)
        return None if run is None else self._to_backtest(run)

    def newest_backtest_run(self) -> BacktestRun | None:
        """Return which backtest `latest_backtest` is, without its statistics."""
        run = self._backtest_run(None)
        if run is None:
            return None
        created_at = datetime.fromisoformat(run["created_at"])
        return BacktestRun(run["id"], date.fromisoformat(run["as_of_date"]), created_at)

    def backtest_for_date(self, as_of: date) -> BacktestResult | None:
        """Return the newest backtest of an as-of date; None if there is none."""
        run = self._backtest_run(as_of)
        return None if run is None else self._to_backtest(run)

    def backtest_statistic(
        self, subject: Subject, horizon: int, regime: Regime, as_of: date | None = None
    ) -> Statistic | None:
        """Return one statistic without loading the others; None if there is none.

        Args:
            subject: What the statistic is about.
            horizon: Sessions from the case day to the exit.
            regime: Which days count.
            as_of: Look in the newest backtest of this date; in the latest if omitted.
        """
        run = self._backtest_run(as_of)
        if run is None:
            return None
        row = self._connection.execute(
            "SELECT * FROM backtest_statistics WHERE run_id = ? AND subject_kind = ?"
            " AND subject_key = ? AND horizon = ? AND regime = ?",
            (run["id"], subject.kind, subject.key, horizon, regime),
        ).fetchone()
        return None if row is None else _to_statistic(row)

    def _backtest_run(self, as_of: date | None) -> sqlite3.Row | None:
        """Return the row of the newest backtest, of a date or of all."""
        return self._connection.execute(
            "SELECT * FROM backtest_runs WHERE check_horizons IS NOT NULL"
            " AND (:day IS NULL OR as_of_date = :day) ORDER BY id DESC LIMIT 1",
            {"day": as_of.isoformat() if as_of else None},
        ).fetchone()

    def _to_backtest(self, run: sqlite3.Row) -> BacktestResult:
        # They were added in the order of the result.
        rows = self._connection.execute(
            "SELECT * FROM backtest_statistics WHERE run_id = ? ORDER BY id", (run["id"],)
        )
        return BacktestResult(
            as_of=date.fromisoformat(run["as_of_date"]),
            created_at=datetime.fromisoformat(run["created_at"]),
            preset=run["preset"],
            definition=BacktestDefinition(
                horizons=tuple(json.loads(run["horizons"])),
                check_horizons={
                    Strategy(name): tuple(horizons)
                    for name, horizons in json.loads(run["check_horizons"]).items()
                },
                band_width=run["band_width"],
                min_cases=run["min_cases"],
                market_threshold=run["market_threshold"],
                benchmark=run["benchmark"],
                weights_version=run["weights_version"],
            ),
            statistics=[_to_statistic(row) for row in rows],
        )

    def _load(self, run: ScanRun | None, *, with_chances: bool) -> ScanResult | None:
        """Return a run with its stocks."""
        if run is None:
            return None
        # They were added in the order of the result.
        stocks = self._connection.execute(
            "SELECT * FROM scan_results WHERE run_id = ? ORDER BY id", (run.id,)
        ).fetchall()
        rated = [
            _to_scan_row(stock, with_chance=with_chances) for stock in stocks if stock["eligible"]
        ]
        return ScanResult(
            scan_date=run.scan_date,
            created_at=run.created_at,
            preset=run.preset,
            counts=run.counts,
            market=run.market,
            change_sessions=run.change_sessions,
            min_rating=run.min_rating,
            rows=[row for row in rated if row.unranked is None],
            excluded=[_to_excluded(stock) for stock in stocks if not stock["eligible"]],
            unranked=[row for row in rated if row.unranked is not None],
            weights_version=run.weights_version,
        )


def no_scan_text(store: AppStore, scan_date: date | None = None) -> str:
    """Return why `find_run` finds no scan, of a date or at all."""
    if store.has_old_scan(scan_date):
        return OLD_SCAN_TEXT if scan_date is None else old_scan_text(scan_date)
    return NO_SCAN_TEXT if scan_date is None else f"No scan is stored for {scan_date}."


def no_backtest_text(store: AppStore, as_of: date | None = None) -> str:
    """Return why there is no backtest to show, of a date or at all."""
    if store.has_old_backtest(as_of):
        return OLD_BACKTEST_TEXT if as_of is None else old_backtest_text(as_of)
    return NO_BACKTEST_YET_TEXT if as_of is None else f"No backtest is stored for {as_of}."


def _to_json(value: object) -> str:
    """Write a value as JSON; dates and times in it become ISO texts."""
    return json.dumps(value, allow_nan=False, default=lambda moment: moment.isoformat())


def _row_columns(row: ScanRow) -> dict[str, object]:
    return {
        "ticker": row.ticker,
        "name": row.name,
        "sector": row.sector,
        "close": row.close,
        "eligible": True,
        "outside_list": row.unranked is not None and row.unranked.outside_list,
        "exclusion_reasons": _to_json(row.unranked.failed_filters if row.unranked else []),
        "ratings": _to_json({name: asdict(rating) for name, rating in row.ratings.items()}),
        "best_strategy": row.best_strategy,
        "group_scores": _to_json(row.group_scores),
        "signals": _to_json(row.signals),
        "details": _to_json(row.details),
        "quality": None if row.quality is None else _to_json(asdict(row.quality)),
        "timing_only_reason": row.no_quality_reason,
        "earnings": None if row.earnings is None else _to_json(asdict(row.earnings)),
        "chance": None if row.chance is None else _to_json(asdict(row.chance)),
        "warnings": None if row.warnings is None else _to_json(row.warnings),
    }


def _excluded_columns(stock: ExcludedStock) -> dict[str, object]:
    return {
        "ticker": stock.ticker,
        "name": stock.name,
        "sector": stock.sector,
        "close": stock.close,
        "eligible": False,
        "outside_list": stock.outside_list,
        "exclusion_reasons": _to_json(stock.reasons),
    }


def _statistic_columns(statistic: Statistic) -> dict[str, object]:
    return {
        "subject_kind": statistic.subject.kind,
        "subject_key": statistic.subject.key,
        "horizon": statistic.horizon,
        "regime": statistic.regime,
        **asdict(statistic.summary),
        "enough_cases": statistic.enough_cases,
    }


def _to_statistic(row: sqlite3.Row) -> Statistic:
    return Statistic(
        subject=Subject(SubjectKind(row["subject_kind"]), row["subject_key"]),
        horizon=row["horizon"],
        regime=Regime(row["regime"]),
        summary=Summary(**{field.name: row[field.name] for field in fields(Summary)}),
        enough_cases=bool(row["enough_cases"]),
    )


def _to_run(row: sqlite3.Row) -> ScanRun:
    return ScanRun(
        id=row["id"],
        scan_date=date.fromisoformat(row["scan_date"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        preset=row["preset"],
        counts=ScanCounts(
            members=row["members"],
            eligible=row["eligible"],
            excluded_by_reason=json.loads(row["excluded_by_reason"]),
        ),
        market=MarketDay(**json.loads(row["market"])),
        change_sessions=row["change_sessions"],
        min_rating=row["min_rating"],
        weights_version=row["weights_version"],
    )


def _to_scan_row(row: sqlite3.Row, *, with_chance: bool) -> ScanRow:
    return ScanRow(
        ticker=row["ticker"],
        name=row["name"],
        sector=row["sector"],
        close=row["close"],
        ratings=_to_ratings(row["ratings"]),
        best_strategy=row["best_strategy"],
        group_scores=json.loads(row["group_scores"]),
        signals=json.loads(row["signals"]),
        details=json.loads(row["details"]),
        quality=None if row["quality"] is None else _to_quality(json.loads(row["quality"])),
        no_quality_reason=row["timing_only_reason"],
        earnings=None if row["earnings"] is None else _to_earnings(json.loads(row["earnings"])),
        chance=_to_chance(json.loads(row["chance"])) if with_chance and row["chance"] else None,
        warnings=None if row["warnings"] is None else json.loads(row["warnings"]),
        unranked=_to_unranked(row),
    )


def _to_unranked(row: sqlite3.Row) -> Unranked | None:
    outside, failed = bool(row["outside_list"]), json.loads(row["exclusion_reasons"])
    return Unranked(outside, failed) if outside or failed else None


def _to_ratings(document: str) -> dict[str, StockRating]:
    return {name: StockRating(**rating) for name, rating in json.loads(document).items()}


def _to_quality(document: dict[str, Any]) -> DatedQuality:
    quality, periods = document["quality"], document["periods"]
    figures = {
        name: FigureScore(**{**entry, "scope": entry["scope"] and FigureScope(entry["scope"])})
        for name, entry in quality["figures"].items()
    }
    return DatedQuality(
        quality=CompanyQuality(**{**quality, "figures": figures}),
        fetched_at=datetime.fromisoformat(document["fetched_at"]),
        periods=ReportingPeriods(**{name: _to_day(day) for name, day in periods.items()}),
    )


def _to_earnings(document: dict[str, Any]) -> NextEarnings:
    return NextEarnings(**{**document, "date": _to_day(document["date"])})


def _to_chance(document: dict[str, Any]) -> StockChance:
    span = document["span"]
    return StockChance(
        **{
            **document,
            "span": None if span is None else TimeSpan(span),
            "horizons": tuple(HorizonChance(**entry) for entry in document["horizons"]),
        }
    )


def _to_day(text: str | None) -> date | None:
    return None if text is None else date.fromisoformat(text)


def _to_excluded(row: sqlite3.Row) -> ExcludedStock:
    return ExcludedStock(
        ticker=row["ticker"],
        name=row["name"],
        sector=row["sector"],
        close=row["close"],
        reasons=json.loads(row["exclusion_reasons"]),
        outside_list=bool(row["outside_list"]),
    )
