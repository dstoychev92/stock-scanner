import logging
from pathlib import Path

import pytest

from stock_scanner.config import Settings
from stock_scanner.logging_setup import setup_logging


@pytest.mark.usefixtures("restore_logging")
def test_messages_reach_the_configured_file(tmp_path: Path, settings: Settings) -> None:
    file = tmp_path / "logs" / "app.log"
    setup_logging(settings.logging.model_copy(update={"file": file, "level": "INFO"}))
    logging.getLogger("stock_scanner.test").info("hello file")
    logging.getLogger("stock_scanner.test").debug("too detailed")
    text = file.read_text()
    assert "INFO stock_scanner.test: hello file" in text
    assert "too detailed" not in text
