"""The desktop notification after a scan run with new alerts, behind one small interface.

It names stocks and nothing else that is recorded: no price, no level and no amount.
"""

import logging
import subprocess
import sys
from collections.abc import Callable, Sequence
from typing import Protocol

from stock_scanner.about import APP_NAME
from stock_scanner.alerts.alert import LoggedAlert
from stock_scanner.alerts.definitions import AlertLevel
from stock_scanner.alerts.texts import notification_text
from stock_scanner.config import Settings

logger = logging.getLogger(__name__)

_MAC = "darwin"
_OSASCRIPT = "/usr/bin/osascript"
# The texts are arguments of the script and never a part of it, so nothing in them can run.
_SCRIPT = (
    "on run argv",
    "display notification (item 2 of argv) with title (item 1 of argv)",
    "end run",
)
_TIMEOUT_SECONDS = 10


class Notifier(Protocol):
    """Shows a short message to the user outside the app."""

    def notify(self, title: str, text: str) -> None:
        """Show a message. It may raise any error; the caller goes on."""


NotifierFactory = Callable[[Settings], Notifier | None]


class MacNotifier:
    """Shows messages in the notification centre of macOS."""

    def notify(self, title: str, text: str) -> None:
        """Show a message.

        Raises:
            OSError, subprocess.SubprocessError: If the system refuses it.
        """
        lines = [part for line in _SCRIPT for part in ("-e", line)]
        subprocess.run(
            [_OSASCRIPT, *lines, title, text],
            check=True,
            capture_output=True,
            timeout=_TIMEOUT_SECONDS,
        )


def make_notifier(settings: Settings) -> Notifier | None:
    """Create the notifier of this system; None if there is none or it is switched off."""
    if settings.alerts.notify == "off" or sys.platform != _MAC:
        return None
    return MacNotifier()


def notify_about(alerts: Sequence[LoggedAlert], notifier: Notifier, settings: Settings) -> None:
    """Tell the user about new alerts of the levels that the settings choose, in one message.

    A failure is only logged.
    """
    choice = settings.alerts.notify
    if choice == "off":
        return
    only_serious = choice == "serious"
    chosen = [alert for alert in alerts if not only_serious or alert.level is AlertLevel.SERIOUS]
    if not chosen:
        return
    try:
        notifier.notify(APP_NAME, notification_text(chosen, only_serious=only_serious))
    except Exception as error:
        logger.warning("the desktop notification failed: %s", type(error).__name__)
