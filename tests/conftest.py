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
