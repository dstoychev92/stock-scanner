"""Writes, checks and stores the explanations of some stocks of a scan."""

import logging
from collections.abc import Mapping, Sequence
from datetime import date, datetime

from stock_scanner.backtest.result import BacktestResult
from stock_scanner.company.refresh import Clock, FailureCounter, ProgressCallback, utc_now
from stock_scanner.config import Settings
from stock_scanner.explain.ask import ask_model
from stock_scanner.explain.checks import checked_explanation
from stock_scanner.explain.cost import reaches_limit, usage_cost
from stock_scanner.explain.guidance import NO_GUIDANCE, Guidance
from stock_scanner.explain.inputs import StockInput, build_input
from stock_scanner.explain.prompt import PROMPT_VERSION, system_prompt
from stock_scanner.explain.provider import (
    NO_USAGE,
    BadRequestError,
    ExplanationError,
    ExplanationRequest,
    ModelKeyError,
    ModelUnavailableError,
)
from stock_scanner.explain.report import ExplainReport, StopReason
from stock_scanner.explain.schema import answer_schema
from stock_scanner.explain.selection import SAMPLE_PROVIDER, SelectedModel
from stock_scanner.explain.texts import NOT_RATED_TEXT, cap_text
from stock_scanner.history.recall import past_entries
from stock_scanner.scan import ScanResult
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import (
    ExplanationKey,
    ExplanationRecord,
    ExplanationStore,
)
from stock_scanner.storage.history_store import HistoryStore

logger = logging.getLogger(__name__)


def explain_stocks(
    tickers: Sequence[str],
    scan: ScanResult,
    backtest: BacktestResult,
    model: SelectedModel,
    store: ExplanationStore,
    companies: CompanyStore,
    settings: Settings,
    *,
    history: HistoryStore | None = None,
    held: Mapping[str, date] | None = None,
    guidance: Guidance = NO_GUIDANCE,
    now: Clock = utc_now,
    on_progress: ProgressCallback | None = None,
) -> ExplainReport:
    """Write the explanations of some stocks, one after the other, and store each at once.

    A stored explanation of the same input by the same model is used again without a request.
    A stock that fails does not stop the others. The run stops when the key or the request is
    not accepted, when the model is unavailable several times in a row, and when the
    explanations of the day (UTC) have cost `[explain] max_cost_per_day_usd`.

    Args:
        tickers: Canonical tickers in the order of their turns; duplicates are ignored.
        scan: The scan that the stocks are in.
        backtest: The statistics of past cases.
        model: Who writes the explanations.
        store: Where they are kept.
        companies: Holds the news.
        settings: Application settings.
        history: Holds the earlier entries about the stocks; None to give the model none.
        held: Since when the user holds stocks, by ticker. The model is told that date, no more.
        guidance: The approved lessons and the record of the model, as of the scan date.
        now: Returns the current time.
        on_progress: Called after every ticker with the finished and total tickers.
    """
    wanted = list(dict.fromkeys(tickers))
    rows = {row.ticker: row for row in scan.rated}
    since = held or {}
    writer = _Writer(model, settings, scan)
    cap = settings.explain.max_cost_per_day_usd
    counter = FailureCounter(settings.explain.max_consecutive_failures)
    written: list[str] = []
    reused: list[str] = []
    failed: dict[str, str] = {}
    usage, cost = NO_USAGE, 0.0
    stop: tuple[StopReason, str] | None = None

    for ticker in wanted:
        if ticker not in rows:
            failed[ticker] = NOT_RATED_TEXT
        else:
            news = companies.news(ticker, settings.explain.max_news)
            earlier = (
                ()
                if history is None
                else past_entries(
                    history, ticker, scan.scan_date, settings.history.entries_for_explanation
                )
            )
            stock = build_input(
                scan, rows[ticker], backtest, news, settings, earlier, since.get(ticker), guidance
            )
            if store.reusable(writer.key(stock)) is not None:
                reused.append(ticker)
            else:
                moment = now()
                spent = store.cost_of_day(moment.date())
                if reaches_limit(spent, cap, model.prices):
                    stop = (StopReason.COST_CAP, cap_text(spent, cap))
                    break
                record, error = writer.write(stock, moment)
                store.add(record)
                usage += record.usage
                cost += record.cost_usd
                if error is None:
                    written.append(ticker)
                else:
                    logger.error("%s: no explanation, %s", ticker, error)
                    failed[ticker] = str(error)
                stop = _stop(error, counter)
        if on_progress is not None:
            on_progress(len(written) + len(reused) + len(failed), len(wanted))
        if stop is not None:
            break

    done = {*written, *reused, *failed}
    if stop is not None:
        logger.error("Explanations: stopped, %s", stop[1])
    logger.info(
        "Explanations: %d written, %d reused, %d failed", len(written), len(reused), len(failed)
    )
    return ExplainReport(
        tickers=wanted,
        written=written,
        reused=reused,
        failed=failed,
        not_attempted=[ticker for ticker in wanted if ticker not in done],
        stop_reason=None if stop is None else stop[0],
        stop_detail=None if stop is None else stop[1],
        usage=usage,
        cost_usd=cost,
        is_sample=model.provider == SAMPLE_PROVIDER,
    )


def _stop(error: ExplanationError | None, counter: FailureCounter) -> tuple[StopReason, str] | None:
    """Return why a run cannot go on after a stock; None if it can."""
    match error:
        case ModelKeyError():
            return StopReason.KEY, str(error)
        case BadRequestError():
            return StopReason.BAD_REQUEST, str(error)
        case ModelUnavailableError():
            reason = counter.failure(error)
            return None if reason is None else (StopReason.UNAVAILABLE, reason)
        case _:
            # A refusal or a wrong answer is still an answer.
            counter.success()
            return None


class _Writer:
    """Asks one model about the stocks of one scan."""

    def __init__(self, model: SelectedModel, settings: Settings, scan: ScanResult) -> None:
        self._model = model
        self._settings = settings
        self._scan_date = scan.scan_date
        self._prompt = system_prompt(settings)
        self._schema = answer_schema()

    def key(self, stock: StockInput) -> ExplanationKey:
        """Return what a stored explanation must have in common to be used again."""
        return ExplanationKey(
            ticker=stock.ticker,
            scan_date=self._scan_date,
            provider=self._model.provider,
            model=self._model.model,
            effort=self._model.effort,
            prompt_version=PROMPT_VERSION,
            fingerprint=stock.fingerprint,
        )

    def write(
        self, stock: StockInput, moment: datetime
    ) -> tuple[ExplanationRecord, ExplanationError | None]:
        """Ask for one explanation, again after an unusable answer; return what to store."""
        request = ExplanationRequest(self._prompt, stock.text, self._schema, self._model.model)
        reply = ask_model(
            self._model,
            request,
            lambda answer: checked_explanation(answer, stock, self._settings),
            self._settings.explain.attempts,
            stock.ticker,
        )
        record = ExplanationRecord(
            key=self.key(stock),
            created_at=moment,
            answered_by=reply.answered_by,
            input_document=stock.text,
            explanation=reply.content,
            failure=None if reply.error is None else str(reply.error),
            attempts=reply.attempts,
            usage=reply.usage,
            cost_usd=usage_cost(reply.usage, self._model.prices),
        )
        return record, reply.error
