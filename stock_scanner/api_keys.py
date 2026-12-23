"""API keys, from the process environment or the file `.env`. Nothing else reads that file.

A key is never logged and never part of an error message.
"""

import os
from collections.abc import Mapping
from pathlib import Path

from stock_scanner.config import REPO_ROOT

ENV_FILE = REPO_ROOT / ".env"


class ApiKeyError(Exception):
    """A key is missing or malformed. The message says what to do, without the key."""


def read_api_key(
    name: str, env_file: Path | None = None, environment: Mapping[str, str] | None = None
) -> str:
    """Return the key called `name`. The process environment goes before the file.

    Args:
        name: Name of the variable, for example `FINNHUB_API_KEY`.
        env_file: The file to read; `ENV_FILE` if omitted. It may be missing.
        environment: Replaces the process environment.

    Raises:
        ApiKeyError: If the key is missing, empty or not usable as a key.
    """
    path = ENV_FILE if env_file is None else env_file
    variables = os.environ if environment is None else environment
    key = variables.get(name, "").strip() or _read_env_file(path).get(name, "")
    if not key:
        raise ApiKeyError(f"{name} is not set. Add the line {name}=<your key> to the file {path}")
    # A key with other characters would be quoted in the error of the HTTP library.
    if not (key.isascii() and key.isprintable() and " " not in key):
        raise ApiKeyError(f"{name} has characters that no key has. Check it in the file {path}")
    return key


def _read_env_file(path: Path) -> dict[str, str]:
    """Return the `NAME=value` lines of a file; quotes around a value are dropped."""
    if not path.exists():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.partition("=")
        if separator and not line.lstrip().startswith("#"):
            values[name.strip()] = value.strip().strip("\"'")
    return values
