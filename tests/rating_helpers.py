"""Ratings of made-up stocks, for tests that do not care about signals."""

from dataclasses import replace

from stock_scanner.config import REPO_ROOT, load_settings
from stock_scanner.rating import best_strategy, strategy_rating
from stock_scanner.scan import ScanRow, StockRating
from stock_scanner.strategies import Strategy

STRATEGIES_SETTINGS = load_settings(local_path=REPO_ROOT / "tests/none.toml").strategies


def signs_rating(strategy: Strategy, signs: float, change: float | None = None) -> StockRating:
    """Return a rating without company quality; every component has the same score."""
    own = STRATEGIES_SETTINGS.of(strategy)
    scores = dict.fromkeys(own.components, float(signs))
    made = strategy_rating(scores, own, None)
    return StockRating(
        rating=made.rating,
        signs=made.signs,
        signs_only=made.signs_only,
        scores=scores,
        contributions=made.contributions,
        quality_points=made.quality_points,
        signs_change=change,
        rating_change=change,
    )


def signs_ratings_of(
    short: float, medium: float, long: float, change: float | None = None
) -> dict[str, StockRating]:
    """Return the three ratings of a stock without company quality, by strategy."""
    values = zip(Strategy, (short, medium, long), strict=True)
    return {str(strategy): signs_rating(strategy, value, change) for strategy, value in values}


def rated_row(
    ticker: str, short: float, medium: float, long: float, change: float | None = None
) -> ScanRow:
    """Return a stock with these ratings, without company quality."""
    ratings = signs_ratings_of(short, medium, long, change)
    return with_best(ScanRow(ticker, ticker, "Tech", 10.0, ratings, None, {}, [], {}))


def with_ratings(row: ScanRow, short: float, medium: float, long: float) -> ScanRow:
    """Return a stock with other final ratings; what they are made of stays as it is."""
    values = dict(zip(Strategy, (short, medium, long), strict=True))
    ratings = {name: replace(row.ratings[name], rating=values[Strategy(name)]) for name in values}
    return with_best(replace(row, ratings=ratings))


def with_best(row: ScanRow) -> ScanRow:
    """Return a stock with the best strategy that fits its ratings."""
    values = {name: rating.rating for name, rating in row.ratings.items()}
    best = best_strategy(values, STRATEGIES_SETTINGS.min_rating)
    return replace(row, best_strategy=None if best is None else str(best))
