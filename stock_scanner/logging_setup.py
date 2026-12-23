"""Logging to the console and to a rotating file."""

import logging
from logging.handlers import RotatingFileHandler

from stock_scanner.config import LoggingSettings

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def setup_logging(settings: LoggingSettings) -> None:
    """Send log messages to the console and the log file, replacing earlier handlers."""
    settings.file.parent.mkdir(parents=True, exist_ok=True)
    handlers = [
        logging.StreamHandler(),
        RotatingFileHandler(
            settings.file,
            maxBytes=settings.max_bytes,
            backupCount=settings.backup_count,
            encoding="utf-8",
        ),
    ]
    logging.basicConfig(level=settings.level, format=_FORMAT, handlers=handlers, force=True)
