from pathlib import Path

import pytest

from stock_scanner.config import Settings, load_settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """The committed defaults, without the developer's local overrides."""
    return load_settings(local_path=tmp_path / "no-local-settings.toml")
