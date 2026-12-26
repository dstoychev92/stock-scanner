"""What the user has approved, as the rest of the application uses it.

`settings_in_effect` is the one way from the settings of the files to those that ratings are
computed with. Every path that rates something calls it once at its start; the settings that the
application was started with stay the untouched defaults.
"""

from contextlib import closing
from datetime import date

from stock_scanner.config import Settings
from stock_scanner.explain.guidance import Guidance
from stock_scanner.explain.selection import SAMPLE_PROVIDER
from stock_scanner.history.entry import Track
from stock_scanner.learning.calibration import outlooks_of_model, own_record
from stock_scanner.learning.lessons import given_lessons
from stock_scanner.learning.weights import with_weights
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.learning_store import LearningStore


def settings_in_effect(settings: Settings) -> Settings:
    """Return the settings with the approved weights put in.

    Without an approved change these are the same settings. Calling it again changes nothing.
    """
    with closing(LearningStore(settings.storage.app_db)) as store:
        return with_weights(settings, store.newest_weights())


def guidance_in_effect(settings: Settings, provider: str, model: str, scan_date: date) -> Guidance:
    """Return what a model is told beside the data about a stock.

    Args:
        settings: Application settings.
        provider: The provider of the model that is asked.
        model: Its id.
        scan_date: The date that it is asked about. Its record holds nothing that was decided later.
    """
    with closing(LearningStore(settings.storage.app_db)) as store:
        lessons = store.newest_lessons()
    record = None
    # The stand-in has no record: samples never count.
    if provider != SAMPLE_PROVIDER:
        with closing(HistoryStore(settings.storage.app_db)) as log:
            entries, outcomes = log.explained_entries(Track.MAIN), log.outcomes()
        calendar = MarketCalendar(settings.market)
        outlooks = outlooks_of_model(
            provider, model, entries, outcomes, scan_date, settings, calendar
        )
        record = own_record(outlooks, scan_date, settings)
    return Guidance(
        lessons_version=0 if lessons is None else lessons.version,
        lessons=() if lessons is None else given_lessons(lessons.lessons),
        own_record=record,
    )
