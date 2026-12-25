from pathlib import Path

import pytest
from pydantic import ValidationError

from stock_scanner.config import REPO_ROOT, ChartSettings, Settings, load_settings


def load_with(tmp_path: Path, text: str) -> Settings:
    local = tmp_path / "local.toml"
    local.write_text(text)
    return load_settings(local_path=local)


def test_defaults_load(settings: Settings) -> None:
    assert settings.universe.preset == "sp1500"
    assert settings.universe.reference_tickers == ["SPY", "^VIX"]
    assert settings.prices.history_years == 10
    assert settings.market.calendar == "XNYS"
    assert settings.storage.price_db == REPO_ROOT / "data" / "prices.sqlite"


def test_no_paid_model_is_used_by_default(settings: Settings) -> None:
    explain = settings.explain
    assert explain.provider == "sample"
    assert explain.model == "claude-sonnet-5-6"
    prices = {key: (model.input_price, model.output_price) for key, model in explain.models.items()}
    assert prices == {
        "claude-sonnet-5-6": (2.0, 10.0),
        "claude-haiku-5-5": (0.1, 0.5),
        "claude-opus-5-6": (4.0, 20.0),
    }


def test_local_file_overrides_only_its_own_keys(tmp_path: Path, settings: Settings) -> None:
    changed = load_with(tmp_path, "[prices]\nhistory_years = 5\n[prices.retry]\nmax_attempts = 2\n")
    assert changed.prices.history_years == 5
    assert changed.prices.retry.max_attempts == 2
    assert changed.prices.retry.multiplier == settings.prices.retry.multiplier
    assert changed.prices.batch_size == settings.prices.batch_size


@pytest.mark.parametrize(
    "text",
    [
        "[prices]\nhistory_years = 7\n",
        "[prices]\nbatch_size = 0\n",
        "[prices]\nbatch_sise = 10\n",
        '[universe]\npreset = "unknown"\n',
        '[universe]\nbenchmark = "QQQ"\n',
        "[signals]\nsma_short = 50\n",
        "[signals.breakout]\nretest_max_sessions = 2\n",
        "[signals.momentum]\nmacd_fast = 26\n",
        "[strategies]\nmin_rating = 101\n",
        "[strategies.long_term]\nquality_weight = 1.1\n",
        "[strategies.long_term]\nquality_weight = -0.1\n",
        "[strategies.short_term]\ncheck_horizons = []\n",
        "[strategies.long_term]\ncheck_horizons = [252, 60]\n",
        '[strategies.short_term.components.uptrend]\nsignals = ["T9"]\n',
        '[strategies.short_term.components.uptrend]\nsignals = ["T1", "T1"]\n',
        "[strategies.short_term.components.uptrend]\nsignals = []\n",
        # A warning sign is no part of a rating.
        '[strategies.short_term.components.uptrend]\nsignals = ["W1"]\n',
        '[strategies.short_term.components.uptrend]\nmode = "most"\n',
        "[strategies.short_term.components.uptrend]\nweight = -1\n",
        "[strategies.short_term.components]\nentry_trigger.weight = 0\nuptrend.weight = 0\n"
        "volume.weight = 0\n",
        '[strategies.short_term.components.luck]\nweight = 1\nmode = "any"\nsignals = ["T1"]\n',
        '[market_conditions]\nvolatility_index = "^VXN"\n',
        "[market_conditions.weights]\nindex_trend = 0\nbreadth = 0\nhighs_lows = 0\n"
        "volatility = 0\n",
        "[scan]\nmin_date_coverage = 1.1\n",
        "[backtest]\nhorizons = [20, 5]\n",
        "[backtest]\nhorizons = [0, 20]\n",
        "[backtest]\ndefault_horizon = 21\n",
        "[backtest]\nband_width = 15\n",
        "[backtest]\nmin_cases = 0\n",
        "[backtest]\nvalidation_threshold = 0\n",
        "[quality]\nmin_group_size = 0\n",
        "[history]\ntrack_sessions = 0\n",
        "[history]\ngive_up_sessions = 0\n",
        "[track_record]\nmin_cases = 0\n",
        "[track_record]\nband_width = 15\n",
        "[track_record]\nlate_after_sessions = 0\n",
        "[quality]\nmin_figures = 0\n",
        "[quality]\nmin_figures = 10\n",
        "[quality.weights]\nunknown = 1\n",
        "[quality.weights]\nrevenue_growth = 0\nearnings_growth = 0\noperating_margin = 0\n"
        "free_cash_flow = 0\ndebt = 0\npe = 0\nearnings_surprise = 0\ngrowth_consistency = 0\n"
        "valuation_history = 0\n",
        "[company]\nmax_age_days = 6\n",
        "[company.profile]\nmax_age_days = 0\n",
        "[company.profile]\nsummary_sentences = 0\n",
        "[company.profile.size_classes]\nlarge = 300_000_000_000\n",
        "[company.figures]\nmin_growth_changes = 6\n",
        "[company.figures]\nmin_valuation_years = 6\n",
        "[company.figures]\nstored_years = 5\n",
        '[company.finnhub]\nbase_url = "http://finnhub.io/api/v1"\n',
        "[company.finnhub]\ncalls_per_minute = 0\n",
        "[company.enrich]\ntop = 0\n",
        '[explain]\nprovider = "openai"\n',
        '[explain]\nmodel = "claude-unknown"\n',
        '[explain]\neffort = "extreme"\n',
        "[explain]\nadjustment_min = 0\nadjustment_max = 0\n",
        "[explain]\nadjustment_min = 1\n",
        "[explain]\nmax_output_tokens = 30000\n",
        "[explain]\nattempts = 0\n",
        "[explain.models.claude-sonnet-5-6]\ninput_price = -1\n",
        '[app]\nhost = "0.0.0.0"\n',
        "[app.charts.ranges.2y]\nname = 'x'\nmonths = 24\ninterval = 'day'\n",
        "[plans]\ncost_per_side = -0.1\n",
        "[plans]\nmin_trades = 0\n",
        "[plans]\ntail_share = 0.5\n",
        "[plans.short_term]\nmin_risk = 0.08\n",
        "[plans.short_term]\nmin_risk = 0\n",
        "[plans.short_term]\nmin_target_r = 2.5\n",
        "[plans.short_term]\nstop_low_sessions = 0\n",
        "[plans.short_term]\natr_sessions = 0\n",
        "[plans.short_term]\nmax_sessions = 0\n",
        "[plans.medium_term]\nmax_risk = 0.02\n",
        "[plans.medium_term]\nmax_sessions = -1\n",
        "[plans.long_term]\nmax_stretch = 0\n",
        "[plans.long_term]\ncompare_sessions = 0\n",
    ],
)
def test_invalid_values_are_rejected(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValidationError):
        load_with(tmp_path, text)


def test_backoff_grows_up_to_the_maximum(tmp_path: Path) -> None:
    retry = load_with(
        tmp_path,
        "[prices.retry]\nbase_delay_seconds = 2\nmultiplier = 3\nmax_delay_seconds = 10\n",
    ).prices.retry
    assert [retry.delay_before_retry(n) for n in (1, 2, 3)] == [2, 6, 10]


def test_every_chart_range_needs_settings(settings: Settings) -> None:
    ranges = settings.app.charts.model_dump()["ranges"]
    del ranges["5y"]
    with pytest.raises(ValidationError, match="5y"):
        ChartSettings(weekly_averages=[10], ranges=ranges)


def test_a_check_reads_enough_history_to_rank_a_stock(tmp_path: Path) -> None:
    # 250 sessions for the filters, and five more for the day that changes are measured from.
    assert load_with(tmp_path, "[check]\npeer_history_sessions = 255").check.news_days == 14
    with pytest.raises(ValidationError, match="must be at least 255"):
        load_with(tmp_path, "[check]\npeer_history_sessions = 254")
