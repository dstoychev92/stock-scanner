import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from stock_scanner.config import Settings, load_settings
from stock_scanner.prices.store import PriceStore


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """The committed defaults, without the developer's local overrides."""
    return load_settings(local_path=tmp_path / "no-local-settings.toml")


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PriceStore]:
    price_store = PriceStore(tmp_path / "prices.sqlite")
    yield price_store
    price_store.close()


@pytest.fixture
def restore_logging() -> Iterator[None]:
    """Undo what `setup_logging` does to the root logger."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    for handler in root.handlers[:]:
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)
