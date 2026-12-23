"""What the application is called, its version and the note shown on every screen."""

import tomllib

from stock_scanner.config import REPO_ROOT

APP_NAME = "Stock scanner"
DISCLAIMER = "This is a research aid, not financial advice."


def app_version() -> str:
    """Return the version from the project file."""
    with (REPO_ROOT / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)["project"]["version"]
