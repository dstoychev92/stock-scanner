"""Typed application settings, loaded from TOML files."""

import tomllib
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    model_validator,
)

from stock_scanner.signals.definitions import SIGNALS
from stock_scanner.strategies import STRATEGIES, Strategy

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


class UniverseFilterSettings(_Section):
    """What a stock must fulfil on a day to be rated on that day."""

    min_price: float = Field(ge=0)
    min_traded_value: float = Field(ge=0)
    traded_value_sessions: int = Field(ge=1)
    min_history_sessions: int = Field(ge=1)


class UniverseSettings(_Section):
    """Which stocks are scanned."""

    preset: str
    reference_tickers: list[str]
    benchmark: str
    presets: dict[str, list[str]]
    filters: UniverseFilterSettings
    refresh: UniverseRefreshSettings

    @model_validator(mode="after")
    def _preset_exists(self) -> "UniverseSettings":
        if self.preset not in self.presets:
            raise ValueError(f"unknown preset {self.preset!r}; known: {sorted(self.presets)}")
        return self

    @model_validator(mode="after")
    def _benchmark_is_downloaded(self) -> "UniverseSettings":
        if self.benchmark not in self.reference_tickers:
            raise ValueError(f"benchmark {self.benchmark!r} is not one of the reference_tickers")
        return self


class BackoffSettings(_Section):
    """Retries with exponential backoff."""

    max_attempts: int = Field(ge=1)
    base_delay_seconds: float = Field(ge=0)
    multiplier: float = Field(ge=1)
    max_delay_seconds: float = Field(ge=0)

    def delay_before_retry(self, retry: int) -> float:
        """Return the seconds to wait before retry number `retry` (1 is the first retry)."""
        delay = self.base_delay_seconds * self.multiplier ** (retry - 1)
        return min(delay, self.max_delay_seconds)


class RetrySettings(BackoffSettings):
    """Retries of the price download, and when it gives up."""

    max_consecutive_failed_batches: int = Field(ge=1)
    single_attempt_after_failures: int = Field(ge=1)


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


class TrendSettings(_Section):
    """Signals T1, T2 and T4."""

    rising_sessions: int = Field(ge=1)
    golden_cross_sessions: int = Field(ge=1)
    weekly_average_weeks: int = Field(ge=2)
    weekly_rising_weeks: int = Field(ge=1)


class BreakoutSettings(_Section):
    """Signals B1, B2 and B3."""

    high_sessions: int = Field(ge=1)
    volume_factor: float = Field(gt=0)
    volume_sessions: int = Field(ge=1)
    year_high_sessions: int = Field(ge=1)
    retest_min_sessions: int = Field(ge=1)
    retest_max_sessions: int = Field(ge=1)
    retest_tolerance: float = Field(ge=0, lt=1)

    @model_validator(mode="after")
    def _retest_range(self) -> "BreakoutSettings":
        if self.retest_max_sessions < self.retest_min_sessions:
            raise ValueError("retest_max_sessions must not be below retest_min_sessions")
        return self


class PullbackSettings(_Section):
    """Signals P1 and P2."""

    touch_sessions: int = Field(ge=1)
    touch_tolerance: float = Field(ge=0, lt=1)


class MomentumSettings(_Section):
    """Signals M1, M2 and M3."""

    rsi_sessions: int = Field(ge=1)
    rsi_oversold: float = Field(gt=0, lt=100)
    rsi_cross_sessions: int = Field(ge=1)
    divergence_sessions: int = Field(ge=1)
    macd_fast: int = Field(ge=1)
    macd_slow: int = Field(ge=1)
    macd_signal: int = Field(ge=1)
    macd_cross_sessions: int = Field(ge=1)

    @model_validator(mode="after")
    def _macd_periods(self) -> "MomentumSettings":
        if self.macd_fast >= self.macd_slow:
            raise ValueError("macd_fast must be below macd_slow")
        return self


class VolumeSettings(_Section):
    """Signals V1 and V2."""

    obv_high_sessions: int = Field(ge=2)
    up_down_sessions: int = Field(ge=1)
    min_up_down_ratio: float = Field(gt=0)


class RelativeStrengthSettings(_Section):
    """Signal R1."""

    rank_sessions: int = Field(ge=1)
    top_share: float = Field(gt=0, le=1)
    benchmark_sessions: int = Field(ge=1)


class SignalSettings(_Section):
    """Periods and thresholds of the buy signals."""

    sma_short: int = Field(ge=1)
    sma_medium: int = Field(ge=1)
    sma_long: int = Field(ge=1)
    swing_side_bars: int = Field(ge=1)
    trend: TrendSettings
    breakout: BreakoutSettings
    pullback: PullbackSettings
    momentum: MomentumSettings
    volume: VolumeSettings
    relative_strength: RelativeStrengthSettings

    @model_validator(mode="after")
    def _average_order(self) -> "SignalSettings":
        if not self.sma_short < self.sma_medium < self.sma_long:
            raise ValueError("sma_short, sma_medium and sma_long must be increasing")
        return self


class RatingColorSettings(_Section):
    """The colour scale of ratings, in HSL."""

    hue_per_point: float = Field(gt=0)
    saturation_percent: int = Field(ge=0, le=100)
    lightness_percent: int = Field(ge=0, le=100)


class RatingSettings(_Section):
    """What all ratings have in common."""

    color: RatingColorSettings


class ComponentMode(StrEnum):
    """How the signals of a component become its score from 0 to 100."""

    ANY = "any"
    SHARE = "share"


class ComponentSettings(_Section):
    """One part of a strategy rating: some signals, and how much they count.

    With the mode `any` the score is 100 as soon as one of the signals is active, with `share` it
    is the share of the signals that are active.
    """

    weight: float = Field(ge=0)
    mode: ComponentMode
    signals: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _known_signals(self) -> "ComponentSettings":
        unknown = [signal for signal in self.signals if signal not in SIGNALS]
        if unknown:
            raise ValueError(f"unknown signals {unknown}; known: {list(SIGNALS)}")
        if len(set(self.signals)) < len(self.signals):
            raise ValueError("a signal counts only once in a component")
        return self


class StrategySettings(_Section):
    """How one strategy is rated, and the horizons at which the backtest checks the rating."""

    quality_weight: float = Field(ge=0, le=1)
    check_horizons: list[Annotated[int, Field(ge=1)]] = Field(min_length=1)
    components: dict[str, ComponentSettings] = Field(min_length=1)

    @property
    def weights(self) -> dict[str, float]:
        """The weights of the components by their id."""
        return {name: component.weight for name, component in self.components.items()}

    @model_validator(mode="after")
    def _some_weight(self) -> "StrategySettings":
        if not any(self.weights.values()):
            raise ValueError("at least one component must have a weight above zero")
        return self

    @model_validator(mode="after")
    def _horizons_increase(self) -> "StrategySettings":
        if self.check_horizons != sorted(set(self.check_horizons)):
            raise ValueError("check_horizons must be increasing")
        return self


class StrategiesSettings(_Section):
    """The strategy ratings, and from which rating on a strategy fits a stock.

    `weights_version` is no setting: it is 0 for the weights of the settings files, and
    `learning/in_effect.py` sets it together with the weights that the user approved. So every
    result can say which weights it was made with.
    """

    min_rating: float = Field(ge=0, le=100)
    short_term: StrategySettings
    medium_term: StrategySettings
    long_term: StrategySettings
    weights_version: int = Field(default=0, ge=0)

    def of(self, strategy: Strategy) -> StrategySettings:
        """Return the settings of one strategy."""
        return getattr(self, strategy)

    @property
    def check_horizons(self) -> dict[Strategy, tuple[int, ...]]:
        """The horizons at which the backtest checks each rating."""
        return {strategy: tuple(self.of(strategy).check_horizons) for strategy in Strategy}

    @model_validator(mode="after")
    def _components_have_names(self) -> "StrategiesSettings":
        for strategy, description in STRATEGIES.items():
            unknown = set(self.of(strategy).components) - set(description.components)
            if unknown:
                raise ValueError(
                    f"unknown components of {strategy}: {sorted(unknown)}; "
                    f"known: {list(description.components)}"
                )
        return self


class QualityWeights(_Section):
    """Weights of the company figures in the quality rating, by the id of the figure."""

    revenue_growth: float = Field(ge=0)
    earnings_growth: float = Field(ge=0)
    operating_margin: float = Field(ge=0)
    free_cash_flow: float = Field(ge=0)
    debt: float = Field(ge=0)
    pe: float = Field(ge=0)
    earnings_surprise: float = Field(ge=0)
    growth_consistency: float = Field(ge=0)
    valuation_history: float = Field(ge=0)

    @model_validator(mode="after")
    def _some_weight(self) -> "QualityWeights":
        if not any(self.model_dump().values()):
            raise ValueError("at least one weight must be above zero")
        return self


class QualitySettings(_Section):
    """How company figures become a quality rating."""

    min_group_size: int = Field(ge=1)
    min_figures: int = Field(ge=1)
    weights: QualityWeights

    @model_validator(mode="after")
    def _enough_figures_exist(self) -> "QualitySettings":
        if self.min_figures > len(QualityWeights.model_fields):
            raise ValueError("min_figures must not be above the number of figures")
        return self


class FigureSettings(_Section):
    """Periods of the company figures, and how much of every series is stored."""

    growth_years: int = Field(ge=1)
    min_growth_changes: int = Field(ge=1)
    valuation_years: int = Field(ge=1)
    min_valuation_years: int = Field(ge=1)
    stored_years: int = Field(ge=1)
    stored_quarters: int = Field(ge=1)

    @model_validator(mode="after")
    def _enough_years(self) -> "FigureSettings":
        if self.min_growth_changes > self.growth_years:
            raise ValueError("min_growth_changes must not be above growth_years")
        if self.min_valuation_years > self.valuation_years:
            raise ValueError("min_valuation_years must not be above valuation_years")
        # One more year than changes: a change needs two years.
        if self.stored_years < max(self.growth_years + 1, self.valuation_years):
            raise ValueError("stored_years must cover growth_years + 1 and valuation_years")
        return self


class EnrichSettings(_Section):
    """Earnings dates and news of the top stocks."""

    top: int = Field(ge=1)
    calendar_days: int = Field(ge=1)
    earnings_days: int = Field(ge=1)
    news_days: int = Field(ge=1)


class FinnhubSettings(_Section):
    """Settings of the Finnhub provider only."""

    base_url: str = Field(pattern=r"^https://")
    calls_per_minute: int = Field(ge=1)
    timeout_seconds: float = Field(gt=0)
    calendar_max_entries: int = Field(ge=1)
    news_full_answer: int = Field(ge=1)
    news_max_calls: int = Field(ge=1)
    calendar_symbols: dict[str, str]
    retry: BackoffSettings


class SizeClassSettings(_Section):
    """The market value in USD from which a company belongs to a size class."""

    mega: float = Field(gt=0)
    large: float = Field(gt=0)
    mid: float = Field(gt=0)
    small: float = Field(gt=0)

    @model_validator(mode="after")
    def _descending(self) -> "SizeClassSettings":
        if not self.mega > self.large > self.mid > self.small:
            raise ValueError("size classes must descend: mega, large, mid, small")
        return self


class ProfileSettings(_Section):
    """Company profiles: their download and the summary that is made of them."""

    max_age_days: int = Field(ge=1)
    delay_seconds: float = Field(ge=0)
    summary_sentences: int = Field(ge=1)
    summary_max_chars: int = Field(ge=20)
    size_classes: SizeClassSettings
    retry: BackoffSettings


class CompanySettings(_Section):
    """Company figures, earnings dates, news and profiles."""

    refresh_after_days: int = Field(ge=1)
    max_age_days: int = Field(ge=1)
    max_consecutive_failures: int = Field(ge=1)
    single_attempt_after_failures: int = Field(ge=1)
    figures: FigureSettings
    enrich: EnrichSettings
    finnhub: FinnhubSettings
    profile: ProfileSettings

    @model_validator(mode="after")
    def _refreshed_before_too_old(self) -> "CompanySettings":
        if self.max_age_days < self.refresh_after_days:
            raise ValueError("max_age_days must not be below refresh_after_days")
        return self


class MarketConditionWeights(_Section):
    """Weights of the four components of the market conditions number."""

    index_trend: float = Field(ge=0)
    breadth: float = Field(ge=0)
    highs_lows: float = Field(ge=0)
    volatility: float = Field(ge=0)

    @model_validator(mode="after")
    def _some_weight(self) -> "MarketConditionWeights":
        if not any(self.model_dump().values()):
            raise ValueError("at least one weight must be above zero")
        return self


class MarketConditionSettings(_Section):
    """The market conditions number."""

    volatility_index: str
    volatility_range_sessions: int = Field(ge=2)
    volatility_max_carry_sessions: int = Field(ge=1)
    weights: MarketConditionWeights


class ScanSettings(_Section):
    """The daily scan."""

    min_date_coverage: float = Field(gt=0, le=1)
    change_sessions: int = Field(ge=1)
    earnings_sessions: int = Field(ge=1)


class BacktestSettings(_Section):
    """The statistics of past signals and ratings."""

    horizons: list[Annotated[int, Field(ge=1)]] = Field(min_length=1)
    default_horizon: int
    band_width: int = Field(ge=1, le=100)
    min_cases: int = Field(ge=1)
    market_threshold: float = Field(ge=0, le=100)
    validation_threshold: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def _horizons_increase(self) -> "BacktestSettings":
        if self.horizons != sorted(set(self.horizons)):
            raise ValueError("horizons must be increasing")
        if self.default_horizon not in self.horizons:
            raise ValueError(f"default_horizon {self.default_horizon} is not one of the horizons")
        return self

    @model_validator(mode="after")
    def _bands_cover_the_scale(self) -> "BacktestSettings":
        if 100 % self.band_width:
            raise ValueError("band_width must divide 100")
        return self


class ChanceFeatureSettings(_Section):
    """Periods of the values that the chance of gain is estimated from."""

    return_sessions: list[Annotated[int, Field(ge=1)]] = Field(min_length=1)
    volatility_sessions: int = Field(ge=2)
    base_sessions: int = Field(ge=2)
    long_range_sessions: int = Field(ge=2)

    @model_validator(mode="after")
    def _periods_make_sense(self) -> "ChanceFeatureSettings":
        if self.return_sessions != sorted(set(self.return_sessions)):
            raise ValueError("return_sessions must be increasing")
        if self.base_sessions >= self.long_range_sessions:
            raise ValueError("base_sessions must be below long_range_sessions")
        return self


class ChanceCheckSettings(_Section):
    """The check of the chance of gain on later years."""

    min_good_years: float = Field(gt=0, le=1)
    min_within_day_auc_margin: float = Field(ge=0, lt=0.5)
    tail_share: float = Field(gt=0, le=0.5)
    band_width: int = Field(ge=1, le=100)

    @model_validator(mode="after")
    def _bands_cover_the_scale(self) -> "ChanceCheckSettings":
        if 100 % self.band_width:
            raise ValueError("band_width must divide 100")
        return self


class BaseBreakoutSettings(_Section):
    """What counts as a breakout from a long low base."""

    max_base_position: float = Field(ge=0, le=1)


class ChanceSettings(_Section):
    """The chance of gain."""

    horizons: list[Annotated[int, Field(ge=1)]] = Field(min_length=4, max_length=4)
    case_steps: list[Annotated[int, Field(ge=1)]]
    ranges: int = Field(ge=2)
    typical_effect: float = Field(gt=0)
    independent_stocks: float = Field(gt=0)
    min_training_sessions: int = Field(ge=1)
    refit_days: int = Field(ge=1)
    min_edge_points: float = Field(ge=0)
    features: ChanceFeatureSettings
    check: ChanceCheckSettings
    base_breakout: BaseBreakoutSettings

    @model_validator(mode="after")
    def _horizons_fit_together(self) -> "ChanceSettings":
        if self.horizons != sorted(set(self.horizons)):
            raise ValueError("horizons must be increasing")
        if len(self.case_steps) != len(self.horizons):
            raise ValueError("case_steps needs one number per horizon")
        return self


class ExplanationModelSettings(_Section):
    """One AI model that can write explanations. Prices are in USD per million tokens."""

    name: str
    input_price: float = Field(ge=0)
    output_price: float = Field(ge=0)


class ExplainSettings(_Section):
    """The written explanations of the top stocks. Their number is `[company.enrich] top`."""

    provider: Literal["sample", "anthropic", "off"]
    model: str
    effort: Literal["low", "medium", "high", "xhigh", "max"]
    # The SDK refuses more than 21,333 tokens for an answer that is not streamed.
    max_output_tokens: int = Field(ge=1, le=21_333)
    max_retries: int = Field(ge=0)
    attempts: int = Field(ge=1)
    max_consecutive_failures: int = Field(ge=1)
    max_cost_per_day_usd: float = Field(ge=0)
    max_news: int = Field(ge=0)
    adjustment_min: int = Field(ge=-100, le=0)
    adjustment_max: int = Field(ge=0, le=100)
    models: dict[str, ExplanationModelSettings]

    @model_validator(mode="after")
    def _model_has_a_price(self) -> "ExplainSettings":
        if self.model not in self.models:
            raise ValueError(f"unknown model {self.model!r}; known: {sorted(self.models)}")
        return self

    @model_validator(mode="after")
    def _adjustment_range(self) -> "ExplainSettings":
        if self.adjustment_min >= self.adjustment_max:
            raise ValueError("adjustment_min must be below adjustment_max")
        return self


class CheckSettings(_Section):
    """The check of one stock on demand. Provider, model and effort are those of `[explain]`."""

    news_days: int = Field(ge=1)
    max_news: int = Field(ge=1)
    reaction_sessions: int = Field(ge=1)
    volume_sessions: int = Field(ge=1)
    cache_hours: float = Field(ge=0)
    max_cost_per_day_usd: float = Field(ge=0)
    max_sessions_behind: int = Field(ge=0)
    price_attempts: int = Field(ge=1)
    peer_history_sessions: int = Field(ge=1)


class HistorySettings(_Section):
    """The history log and what happened after its entries."""

    track_sessions: int = Field(ge=1)
    entries_for_explanation: int = Field(ge=0)
    give_up_sessions: int = Field(ge=1)


class TrackRecordSettings(_Section):
    """The figures on how good the logged outlooks were."""

    min_cases: int = Field(ge=1)
    band_width: int = Field(ge=1, le=50)
    late_after_sessions: int = Field(ge=1)

    @model_validator(mode="after")
    def _bands_cover_the_probabilities(self) -> "TrackRecordSettings":
        # The likelier direction has a probability from 50 to 100.
        if 50 % self.band_width:
            raise ValueError("band_width must divide 50")
        return self


class LearningSettings(_Section):
    """The monthly review: when it proposes something, and what an AI model is told about itself.

    `min_cases` cannot be set below 20: that nothing is proposed from fewer cases is a rule of the
    application and no matter of taste.
    """

    review_days: int = Field(ge=1)
    min_cases: int = Field(ge=20)
    min_dates: int = Field(ge=2)
    min_clear: float = Field(gt=0)
    part_on_score: float = Field(gt=0, le=100)
    min_good_years: float = Field(gt=0, le=1)
    min_years: int = Field(ge=1)
    weight_step: float = Field(gt=0)
    min_weight: float = Field(gt=0)
    max_weight: float = Field(gt=0)
    market_bands: list[Annotated[float, Field(gt=0, lt=100)]] = Field(min_length=1)
    largest_misses: int = Field(ge=0)
    max_lessons: int = Field(ge=1)
    max_lesson_characters: int = Field(ge=1)
    max_cost_per_day_usd: float = Field(ge=0)
    min_scored: int = Field(ge=1)
    lessons_file: RepoPath

    @model_validator(mode="after")
    def _weights_in_order(self) -> "LearningSettings":
        if self.min_weight >= self.max_weight:
            raise ValueError("min_weight must be below max_weight")
        return self

    @model_validator(mode="after")
    def _bands_increase(self) -> "LearningSettings":
        if self.market_bands != sorted(set(self.market_bands)):
            raise ValueError("market_bands must be increasing")
        return self


class StorageSettings(_Section):
    """Database files, and the folder of the lock files."""

    price_db: RepoPath
    app_db: RepoPath
    portfolio_db: RepoPath
    lock_dir: RepoPath


class LoggingSettings(_Section):
    """Log level and rotating log file."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"]
    file: RepoPath
    max_bytes: int = Field(gt=0)
    backup_count: int = Field(ge=0)


ChartRangeId = Literal["3m", "1y", "5y", "10y"]


class ChartInterval(StrEnum):
    """The time that one bar of a price chart covers."""

    DAY = "day"
    WEEK = "week"


class ChartRangeSettings(_Section):
    """One selectable range of the price chart."""

    name: str
    months: int = Field(ge=1)
    interval: ChartInterval


class ChartSettings(_Section):
    """The price chart."""

    weekly_averages: list[Annotated[int, Field(ge=1)]]
    ranges: dict[ChartRangeId, ChartRangeSettings]

    @model_validator(mode="after")
    def _every_range_defined(self) -> "ChartSettings":
        missing = set(get_args(ChartRangeId)) - set(self.ranges)
        if missing:
            raise ValueError(f"chart ranges without settings: {sorted(missing)}")
        return self


class NewsSettings(_Section):
    """The news of a stock on the screen."""

    shown: int = Field(ge=1)
    max_items: int = Field(ge=1)


class HistoryDisplaySettings(_Section):
    """How much of the history log the screens load."""

    outlooks: int = Field(ge=1)
    entries: int = Field(ge=1)
    max_items: int = Field(ge=1)


class AppSettings(_Section):
    """The local web app. It has no login, so only this computer may reach it."""

    host: Literal["127.0.0.1", "localhost"]
    port: int = Field(ge=1, le=65535)
    charts: ChartSettings
    news: NewsSettings
    history: HistoryDisplaySettings


class CliSettings(_Section):
    """Command line output."""

    status_detail_limit: int = Field(ge=0)
    thin_history_rows: int = Field(ge=0)
    scan_top: int = Field(ge=1)
    company_progress_step: int = Field(ge=1)
    company_news: int = Field(ge=0)
    chance_reasons: int = Field(ge=0)


class FixedExitPlanSettings(_Section):
    """What the plans with a stop-loss, a sell level and a time limit have in common."""

    entry_limit: float = Field(ge=0, lt=1)
    min_risk: float = Field(gt=0, lt=1)
    max_risk: float = Field(gt=0, lt=1)
    target_r: float = Field(gt=0)
    min_target_r: float = Field(gt=0)
    max_sessions: int = Field(ge=1)

    @model_validator(mode="after")
    def _bounds_in_order(self) -> "FixedExitPlanSettings":
        if self.min_risk >= self.max_risk:
            raise ValueError("min_risk must be below max_risk")
        if self.min_target_r > self.target_r:
            raise ValueError("min_target_r must not be above target_r")
        return self


class ShortTermPlanSettings(FixedExitPlanSettings):
    """The plan of the short-term strategy."""

    stop_low_sessions: int = Field(ge=1)
    stop_buffer_atr: float = Field(ge=0)
    atr_sessions: int = Field(ge=1)


class MediumTermPlanSettings(FixedExitPlanSettings):
    """The plan of the medium-term strategy."""

    average_buffer: float = Field(ge=0, lt=1)
    low_buffer: float = Field(ge=0, lt=1)


class LongTermPlanSettings(_Section):
    """The plan of the long-term strategy, which is sold below a moving level."""

    entry_limit: float = Field(ge=0, lt=1)
    max_stretch: float = Field(gt=0)
    exit_buffer: float = Field(ge=0, lt=1)
    compare_sessions: int = Field(ge=1)


class PlanSettings(_Section):
    """The rules on how to act, per strategy, and their test on past prices."""

    cost_per_side: float = Field(ge=0, lt=1)
    min_trades: int = Field(ge=1)
    tail_share: float = Field(gt=0, lt=0.5)
    short_term: ShortTermPlanSettings
    medium_term: MediumTermPlanSettings
    long_term: LongTermPlanSettings


class PortfolioSettings(_Section):
    """What can be typed into the portfolio, and how cached prices and splits are read for it."""

    share_decimals: int = Field(ge=0, le=12)
    price_decimals: int = Field(ge=2, le=12)
    max_number: int = Field(gt=0)
    cached_price_digits: int = Field(ge=6, le=15)
    max_plain_smaller: int = Field(ge=1)
    max_plain_larger: int = Field(ge=1)


class AlertSettings(_Section):
    """The rules of the alerts for held stocks, how long they count and who is told."""

    notify: Literal["serious", "all", "off"]
    large_fall_min: float = Field(gt=0, lt=1)
    large_fall_atr: float = Field(ge=0)
    large_fall_always: float = Field(gt=0, lt=1)
    high_volume: float = Field(ge=0)
    volume_sessions: int = Field(ge=1)
    rating_fall_since_purchase: float = Field(gt=0, le=100)
    rating_fall_recent: float = Field(gt=0, le=100)
    recent_sessions: int = Field(ge=1)
    news_adjustment: int = Field(ge=-100, lt=0)
    min_sessions_held: int = Field(ge=1)
    weaker_than_index: float = Field(gt=0)
    market_low: float = Field(ge=0, le=100)
    event_sessions: int = Field(ge=0)
    repeat_after_sessions: int = Field(ge=0)
    after_sessions: list[Annotated[int, Field(ge=1)]] = Field(min_length=1)
    min_alerts: int = Field(ge=1)

    @model_validator(mode="after")
    def _spans_increase(self) -> "AlertSettings":
        if self.after_sessions != sorted(set(self.after_sessions)):
            raise ValueError("after_sessions must be increasing")
        return self

    @model_validator(mode="after")
    def _always_is_the_larger_fall(self) -> "AlertSettings":
        if self.large_fall_always < self.large_fall_min:
            raise ValueError("large_fall_always must be at least large_fall_min")
        return self


class Settings(_Section):
    """All application settings."""

    market: MarketSettings
    universe: UniverseSettings
    prices: PriceSettings
    signals: SignalSettings
    rating: RatingSettings
    strategies: StrategiesSettings
    quality: QualitySettings
    company: CompanySettings
    market_conditions: MarketConditionSettings
    scan: ScanSettings
    backtest: BacktestSettings
    chance: ChanceSettings
    explain: ExplainSettings
    check: CheckSettings
    history: HistorySettings
    track_record: TrackRecordSettings
    storage: StorageSettings
    logging: LoggingSettings
    cli: CliSettings
    app: AppSettings
    plans: PlanSettings
    portfolio: PortfolioSettings
    alerts: AlertSettings
    learning: LearningSettings

    @model_validator(mode="after")
    def _volatility_index_is_downloaded(self) -> "Settings":
        index = self.market_conditions.volatility_index
        if index not in self.universe.reference_tickers:
            raise ValueError(f"volatility_index {index!r} is not one of the reference_tickers")
        return self

    @model_validator(mode="after")
    def _weights_are_judged_on_logged_outcomes(self) -> "Settings":
        # A part of a strategy is judged at the first horizon of the strategy, and the history log
        # finds out what happened only for the horizons of the backtest.
        for strategy, (first, *_) in self.strategies.check_horizons.items():
            if first not in self.backtest.horizons:
                raise ValueError(f"the first of check_horizons of {strategy} must be in horizons")
        return self

    @model_validator(mode="after")
    def _peer_history_is_long_enough(self) -> "Settings":
        # The relative strength of a checked stock is ranked on two days, which are
        # change_sessions apart. On both, every other stock must pass or fail the filters.
        filters = self.universe.filters
        needed = self.scan.change_sessions + max(
            filters.min_history_sessions,
            filters.traded_value_sessions,
            self.signals.relative_strength.rank_sessions + 1,
        )
        if self.check.peer_history_sessions < needed:
            raise ValueError(f"[check] peer_history_sessions must be at least {needed}")
        return self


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
        ValueError: If a value is missing, unknown or invalid (`pydantic.ValidationError` is one).
    """
    values = _read_toml(defaults_path or root / DEFAULTS_FILE)
    local = local_path or root / LOCAL_FILE
    if local.exists():
        values = _merge(values, _read_toml(local))
    if "weights_version" in values.get("strategies", {}):
        raise ValueError("[strategies] weights_version cannot be set in a settings file")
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
