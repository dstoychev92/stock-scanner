import { useStockHistory } from "@/api/queries"
import type { HistoryEntry, Meta } from "@/api/types"
import { LogSourceTag } from "@/components/LogSourceTag"
import { NotCountedTag } from "@/components/NotCountedTag"
import { OutlookBaseRate } from "@/components/OutlookBaseRate"
import { RatingChip } from "@/components/RatingChip"
import {
  formatAdjustment,
  formatCount,
  formatLocalTime,
  formatPrice,
  formatReturn,
  formatScore,
  formatSessionDate,
} from "@/lib/format"

interface HistorySectionProps {
  ticker: string
  meta: Meta
}

/** What the app said about a stock on earlier days, and what the price did then. */
export function HistorySection({ ticker, meta }: HistorySectionProps) {
  const { data: history, error } = useStockHistory(ticker)
  let content = <p className="text-muted-foreground">Loading the history…</p>
  if (history?.empty != null) {
    content = <p className="text-muted-foreground">{history.empty}</p>
  } else if (history) {
    const { entries, total } = history
    content = (
      <>
        <ul className="divide-y border-y">
          {entries.map((entry) => (
            <Entry key={entry.id} entry={entry} meta={meta} />
          ))}
        </ul>
        {entries.length < total && (
          <p className="text-xs text-muted-foreground">
            The newest {formatCount(entries.length)} of {formatCount(total)}{" "}
            entries.
          </p>
        )}
      </>
    )
  } else if (error) {
    content = (
      <p role="alert" className="text-muted-foreground">
        The history could not be loaded. {error.message}
      </p>
    )
  }
  return (
    <section aria-label="History" className="flex flex-col gap-2">
      <h3 className="font-semibold">History</h3>
      {content}
    </section>
  )
}

function Entry({ entry, meta }: { entry: HistoryEntry; meta: Meta }) {
  const { outlook } = entry
  return (
    <li className="flex flex-col gap-1 py-1.5">
      <p className="flex flex-wrap items-baseline gap-x-2">
        <time dateTime={entry.scan_date} className="font-medium tabular-nums">
          {formatSessionDate(entry.scan_date)}
        </time>
        <span className="text-xs text-muted-foreground tabular-nums">
          {entry.group} · close {formatPrice(entry.close)} · logged{" "}
          <time dateTime={entry.logged_at}>
            {formatLocalTime(entry.logged_at)}
          </time>
        </span>
        <LogSourceTag source={entry.source} />
      </p>
      {entry.not_rated.map((reason) => (
        <p key={reason}>Not rated: {reason}</p>
      ))}
      <Ratings entry={entry} />
      {outlook && (
        <div>
          <p className="flex flex-wrap items-center gap-x-1.5">
            <span>{outlook.outlook.sentence}</span>
            {outlook.not_counted && (
              <NotCountedTag notCounted={outlook.not_counted} />
            )}
          </p>
          <p className="text-xs text-muted-foreground">
            {meta.explanation.base_rate.name}:{" "}
            <OutlookBaseRate outlook={outlook.outlook} />
          </p>
        </div>
      )}
      {entry.no_outlook !== null && (
        <p className="text-muted-foreground">{entry.no_outlook}</p>
      )}
      <Outcomes entry={entry} />
    </li>
  )
}

/** The final ratings; the base and the points of the news where these changed it. */
function Ratings({ entry }: { entry: HistoryEntry }) {
  const { ratings, adjustment } = entry
  if (ratings.length === 0) return null
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1">
      {ratings.map(
        ({ id, name, base, final, color, signs_only: signsOnly }) => (
          <li key={id} className="flex items-center gap-1.5 tabular-nums">
            <span>
              {name}
              {adjustment !== null &&
                adjustment !== 0 &&
                `: base ${formatScore(base)}, news ${formatAdjustment(adjustment)}, final`}
            </span>
            <RatingChip
              label={`${name}, final`}
              value={final}
              color={color}
              isSignsOnly={signsOnly}
            />
          </li>
        )
      )}
    </ul>
  )
}

/** The return after each horizon, or when it will be known. */
function Outcomes({ entry: { outcomes, outlook } }: { entry: HistoryEntry }) {
  return (
    <ul className="text-xs tabular-nums">
      {outcomes.map((outcome) => {
        const isOfOutlook =
          outlook?.outlook.horizon_sessions === outcome.horizon
        return (
          <li key={outcome.horizon}>
            After {outcome.horizon} sessions{" "}
            {outcome.price_return !== null ? (
              <>
                <span className="font-medium">
                  {formatReturn(outcome.price_return)}
                </span>
                {isOfOutlook && `, the outlook ${outlook.result}`}
              </>
            ) : (
              <span className="text-muted-foreground">
                {outcome.text}
                {outcome.is_waiting && (
                  <>
                    , decided on{" "}
                    <time dateTime={outcome.decided_on}>
                      {formatSessionDate(outcome.decided_on)}
                    </time>
                  </>
                )}
              </span>
            )}
          </li>
        )
      })}
    </ul>
  )
}
