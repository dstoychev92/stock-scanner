"""Typed application settings, loaded from TOML files."""

import tomllib
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    model_validator,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULTS_FILE = Path("config/defaults.toml")
LOCAL_FILE = Path("config/settings.local.toml")


def _resolve_path(value: Path, info: ValidationInfo) -> Path:
    root = (info.context or {}).get("root", REPO_ROOT)
    return root / value


RepoPath = Annotated[Path, AfterValidator(_resolve_path)]


class _Section(BaseModel):
    """Base for all sections: unknown keys are errors, values are read-only."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class MarketSettings(_Section):
    """The market being scanned."""

    calendar: str
    currency: str
    close_buffer_minutes: int = Field(ge=0)


class IndexSource(_Section):
    """Where the member list of one index comes from and how big it should be."""

    url: str
    ticker_column: str
    name_column: str
    sector_column: str
    min_members: int = Field(gt=0)
    max_members: int = Field(gt=0)


class UniverseRefreshSettings(_Section):
    """How the committed member lists are refreshed."""

    user_agent: str
    timeout_seconds: float = Field(gt=0)
    indexes: dict[str, IndexSource]


class UniverseSettings(_Section):
    """Which stocks are scanned."""

    preset: str
    reference_tickers: list[str]
    presets: dict[str, list[str]]
    refresh: UniverseRefreshSettings

    @model_validator(mode="after")
    def _preset_exists(self) -> "UniverseSettings":
        if self.preset not in self.presets:
            raise ValueError(f"unknown preset {self.preset!r}; known: {sorted(self.presets)}")
        return self


class RetrySettings(_Section):
    """Retries with exponential backoff."""

    max_attempts: int = Field(ge=1)
    base_delay_seconds: float = Field(ge=0)
    multiplier: float = Field(ge=1)
    max_delay_seconds: float = Field(ge=0)
    max_consecutive_failed_batches: int = Field(ge=1)
    single_attempt_after_failures: int = Field(ge=1)

    def delay_before_retry(self, retry: int) -> float:
        """Return the seconds to wait before retry number `retry` (1 is the first retry)."""
        delay = self.base_delay_seconds * self.multiplier ** (retry - 1)
        return min(delay, self.max_delay_seconds)


class YFinanceSettings(_Section):
    """Settings of the yfinance price provider only."""

    threads: int = Field(ge=1)
    timeout_seconds: float = Field(gt=0)
    cache_dir: RepoPath


class PriceSettings(_Section):
    """Daily price download."""

    history_years: Literal[5, 10]
    batch_size: int = Field(ge=1)
    batch_delay_seconds: float = Field(ge=0)
    adjustment_tolerance: float = Field(gt=0, lt=1)
    gap_grace_sessions: int = Field(ge=1)
    history_shrink_tolerance_days: int = Field(ge=0)
    retry: RetrySettings
    yfinance: YFinanceSettings


class StorageSettings(_Section):
    """Database files."""

    price_db: RepoPath


class LoggingSettings(_Section):
    """Log level and rotating log file."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"]
    file: RepoPath
    max_bytes: int = Field(gt=0)
    backup_count: int = Field(ge=0)


class CliSettings(_Section):
    """Command line output."""

    status_detail_limit: int = Field(ge=0)
    thin_history_rows: int = Field(ge=0)


class Settings(_Section):
    """All application settings."""

    market: MarketSettings
    universe: UniverseSettings
    prices: PriceSettings
    storage: StorageSettings
    logging: LoggingSettings
    cli: CliSettings


def load_settings(
    defaults_path: Path | None = None,
    local_path: Path | None = None,
    root: Path = REPO_ROOT,
) -> Settings:
    """Load the defaults, apply the optional local override file and validate.

    Args:
        defaults_path: Defaults file; `config/defaults.toml` under `root` if omitted.
        local_path: Override file; `config/settings.local.toml` under `root` if
            omitted. It may be missing.
        root: Folder that relative paths in the settings start from.

    Raises:
        pydantic.ValidationError: If a value is missing, unknown or invalid.
    """
    values = _read_toml(defaults_path or root / DEFAULTS_FILE)
    local = local_path or root / LOCAL_FILE
    if local.exists():
        values = _merge(values, _read_toml(local))
    return Settings.model_validate(values, context={"root": root})


def _read_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        return tomllib.load(file)


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Return `base` with `override` applied; nested tables are merged key by key."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged
