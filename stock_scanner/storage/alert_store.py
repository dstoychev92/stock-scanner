"""The alerts for held stocks, in the database file of the portfolio.

The log and the ends of alerts are append-only: there is no method to change or delete a row, and
the database refuses both. Which alerts the user has seen, and what the last check of a position
could not tell, are kept apart and can change.
"""

import json
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from sqlite3 import Row

from stock_scanner.alerts.alert import AlertEnd, EndReason, Finding, LoggedAlert, PositionCheck
from stock_scanner.alerts.definitions import TRIGGERS, AlertLevel, FactId, TriggerId
from stock_scanner.storage.portfolio_store import open_portfolio_database
from stock_scanner.storage.sqlite import insert_rows, moment_text

_SELECT = (
    "SELECT a.*, e.ended_on, e.reason, s.seen_at FROM alerts a"
    " LEFT JOIN alert_ends e ON e.alert_id = a.id LEFT JOIN alert_seen s ON s.alert_id = a.id"
)
# The row of the last check of the market, which is no stock.
_MARKET = ""


class AlertStore:
    """Adds, ends, marks and reads alerts. It decides nothing: see `alerts/log.py`."""

    def __init__(self, path: Path) -> None:
        """Open the portfolio's database file, creating or migrating it if needed.

        Raises:
            DatabaseVersionError: If the file is newer than this code.
        """
        self._connection = open_portfolio_database(path)

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    @contextmanager
    def alone(self) -> Iterator[None]:
        """Keep others from writing while the block reads, decides and writes.

        The records of the user cannot change meanwhile either. All that the block writes is stored
        at its end, or nothing if it fails.
        """
        with self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            yield

    def alerts(self, tickers: Collection[str] | None = None) -> list[LoggedAlert]:
        """Return the whole log, or that of some stocks, in the order in which it was written."""
        rows = self._connection.execute(f"{_SELECT} ORDER BY a.id")
        return [_to_alert(row) for row in rows if tickers is None or row["ticker"] in tickers]

    def alerts_of(self, ticker: str | None) -> list[LoggedAlert]:
        """Return the log of one stock, or of the market without a ticker."""
        rows = self._connection.execute(f"{_SELECT} WHERE a.ticker IS ? ORDER BY a.id", (ticker,))
        return [_to_alert(row) for row in rows]

    def current(self) -> list[LoggedAlert]:
        """Return the alerts that are not over."""
        rows = self._connection.execute(f"{_SELECT} WHERE e.alert_id IS NULL ORDER BY a.id")
        return [_to_alert(row) for row in rows]

    def has_current(self) -> bool:
        """Return whether there is an alert that is not over."""
        row = self._connection.execute(
            "SELECT 1 FROM alerts WHERE id NOT IN (SELECT alert_id FROM alert_ends) LIMIT 1"
        ).fetchone()
        return row is not None

    def has_alert(self, alert_id: int) -> bool:
        """Return whether there is an alert with this id."""
        row = self._connection.execute("SELECT 1 FROM alerts WHERE id = ?", (alert_id,)).fetchone()
        return row is not None

    def unseen(self) -> dict[AlertLevel, int]:
        """Return how many alerts per level are neither over nor marked as seen.

        The level is that of the registry, as in `LoggedAlert`, not the one it was logged with.
        """
        rows = self._connection.execute(
            "SELECT trigger_id, COUNT(*) FROM alerts"
            " WHERE id NOT IN (SELECT alert_id FROM alert_ends)"
            " AND id NOT IN (SELECT alert_id FROM alert_seen) GROUP BY trigger_id"
        )
        counts: Counter[AlertLevel] = Counter()
        for trigger, count in rows:
            counts[TRIGGERS[TriggerId(trigger)].level] += count
        return {level: counts[level] for level in AlertLevel}

    def position_ids(self) -> dict[tuple[str, date], int]:
        """Return the ids of the positions by stock and opening day.

        The id of a position is that of its first purchase. A day on which no position was opened,
        only added to, is in the result too.
        """
        rows = self._connection.execute(
            "SELECT ticker, date, MIN(id) AS id FROM transactions WHERE kind = 'buy'"
            " GROUP BY ticker, date"
        )
        return {(row["ticker"], date.fromisoformat(row["date"])): row["id"] for row in rows}

    def checks(self) -> dict[str | None, PositionCheck]:
        """Return the last checks by ticker; that of the market is under None."""
        rows = self._connection.execute("SELECT * FROM alert_checks ORDER BY ticker")
        checks = [
            PositionCheck(
                ticker=row["ticker"] or None,
                scan_date=date.fromisoformat(row["scan_date"]),
                not_checked=tuple(
                    (TriggerId(trigger), reason)
                    for trigger, reason in json.loads(row["not_checked"])
                ),
            )
            for row in rows
        ]
        return {check.ticker: check for check in checks}

    # Writing: only inside `alone`

    def add(
        self,
        ticker: str | None,
        opened_on: date | None,
        finding: Finding,
        scan_date: date,
        moment: datetime,
    ) -> int:
        """Add an alert to the log. Returns its id."""
        row = {
            "ticker": ticker,
            "opened_on": None if opened_on is None else opened_on.isoformat(),
            "trigger_id": finding.trigger,
            "sign": finding.sign,
            # A record only: an alert is shown with the level that the registry has then.
            "level": TRIGGERS[finding.trigger].level,
            "happened_on": finding.happened_on.isoformat(),
            "purchase_id": finding.purchase_id,
            "facts": json.dumps(dict(finding.facts), allow_nan=False),
            "first_logged_on": scan_date.isoformat(),
            "logged_at": moment_text(moment),
        }
        return int(insert_rows(self._connection, "alerts", [row]) or 0)

    def end(self, alert_id: int, end: AlertEnd, moment: datetime) -> None:
        """Store that an alert is over. It cannot be taken back."""
        row = {
            "alert_id": alert_id,
            "ended_on": end.day.isoformat(),
            "reason": end.reason,
            "logged_at": moment_text(moment),
        }
        insert_rows(self._connection, "alert_ends", [row])

    def mark_seen(self, alert_ids: Iterable[int], moment: datetime) -> None:
        """Mark alerts as seen. An earlier mark stays."""
        rows = [{"alert_id": alert_id, "seen_at": moment_text(moment)} for alert_id in alert_ids]
        insert_rows(self._connection, "alert_seen", rows, ignore_existing=True)

    def mark_unseen(self, alert_id: int) -> None:
        """Take the mark of an alert away, if it has one."""
        self._connection.execute("DELETE FROM alert_seen WHERE alert_id = ?", (alert_id,))

    def save_check(self, check: PositionCheck) -> None:
        """Store the last check of a position in place of the one before."""
        self._connection.execute(
            "INSERT OR REPLACE INTO alert_checks (ticker, scan_date, not_checked) VALUES (?, ?, ?)",
            (check.ticker or _MARKET, check.scan_date.isoformat(), json.dumps(check.not_checked)),
        )

    def forget_check(self, ticker: str | None) -> None:
        """Remove the last check of a stock that is no longer held, or of the market."""
        self._connection.execute("DELETE FROM alert_checks WHERE ticker = ?", (ticker or _MARKET,))


def _to_alert(row: Row) -> LoggedAlert:
    end = None
    if row["ended_on"] is not None:
        end = AlertEnd(date.fromisoformat(row["ended_on"]), EndReason(row["reason"]))
    return LoggedAlert(
        id=row["id"],
        ticker=row["ticker"],
        opened_on=None if row["opened_on"] is None else date.fromisoformat(row["opened_on"]),
        finding=Finding(
            trigger=TriggerId(row["trigger_id"]),
            happened_on=date.fromisoformat(row["happened_on"]),
            facts={FactId(name): value for name, value in json.loads(row["facts"]).items()},
            sign=row["sign"],
            purchase_id=row["purchase_id"],
        ),
        first_logged_on=date.fromisoformat(row["first_logged_on"]),
        logged_at=datetime.fromisoformat(row["logged_at"]),
        end=end,
        seen_at=None if row["seen_at"] is None else datetime.fromisoformat(row["seen_at"]),
    )
