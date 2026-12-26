import type { ReactNode } from "react"

import { useLatestScan } from "@/api/queries"
import type {
  Meta,
  Position,
  PurchaseSnapshot,
  ScanRow,
  ShownRating,
  SignalInfo,
  Strategy,
} from "@/api/types"
import { ActiveSigns } from "@/components/ActiveSigns"
import { Hint } from "@/components/Hint"
import { LogSourceTag } from "@/components/LogSourceTag"
import { RatingChip } from "@/components/RatingChip"
import { RatingCheckMark } from "@/features/backtest/RatingCheckMark"
import {
  DASH,
  formatAdjustment,
  formatPoints,
  formatPrice,
  formatScore,
} from "@/lib/format"
import { cn } from "@/lib/utils"

import { DateText } from "./DateText"
import { OutlookLines, OutlookNow } from "./ShownOutlook"

/** What the app shows about a stock at one time, for one column. */
interface Shown {
  scan: ReactNode
  ratings: ShownRating[]
  best: Strategy | null
  /** The ids of the active signs; null where they are not known. */
  signals: string[] | null
  warnings: string[] | null
  outlook: ReactNode
  invalidation: ScanRow["invalidation"]
  marketScore: number | null
  marketText: string | null
  quality: number | null
}

interface PurchaseComparisonProps {
  snapshot: PurchaseSnapshot
  position: Position
  meta: Meta
}

/** The snapshot of a purchase beside the newest scan. */
export function PurchaseComparison({
  snapshot,
  position,
  meta,
}: PurchaseComparisonProps) {
  const now = useShownNow(position, meta)
  const then = shownThen(snapshot, meta)
  const columns = now ? [then, now] : [then]
  const row = (
    name: ReactNode,
    cell: (shown: Shown) => ReactNode,
    key?: string
  ) => (
    <tr key={key}>
      <th
        scope="row"
        className="border-b py-1.5 pr-4 text-left align-top font-normal text-muted-foreground"
      >
        {name}
      </th>
      {columns.map((shown, index) => (
        <td key={index} className="border-b py-1.5 pr-6 align-top">
          {cell(shown)}
        </td>
      ))}
    </tr>
  )
  const signsOf = (kind: SignalInfo["kind"], ids: string[] | null) =>
    ids === null ? (
      DASH
    ) : (
      <ActiveSigns
        signs={meta.signals.filter(
          (sign) => sign.kind === kind && ids.includes(sign.id)
        )}
        none="None"
      />
    )
  const isRated = ({ ratings }: Shown) => ratings.length > 0
  return (
    <>
      <table
        aria-label="At the purchase and now"
        className={cn(
          "table-fixed border-separate border-spacing-0 border-t",
          now ? "w-full max-w-350" : "w-1/2 min-w-150"
        )}
      >
        <thead>
          <tr>
            <th scope="col" className="w-44 border-b py-1.5 text-left">
              <span className="sr-only">What</span>
            </th>
            <th scope="col" className="border-b py-1.5 text-left font-semibold">
              At the purchase
            </th>
            {now && (
              <th
                scope="col"
                className="border-b py-1.5 text-left font-semibold"
              >
                Now
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {row("Scan of", ({ scan }) => scan)}
          {meta.strategies.map(({ id, name, description }) =>
            row(
              <Hint text={description}>{name}</Hint>,
              ({ ratings }) => (
                <RatingParts
                  name={name}
                  rating={ratings.find((entry) => entry.strategy === id)}
                  meta={meta}
                />
              ),
              id
            )
          )}
          {row(
            <Hint text={meta.best_strategy.description}>
              {meta.best_strategy.name}
            </Hint>,
            (shown) =>
              isRated(shown)
                ? (meta.strategies.find(({ id }) => id === shown.best)?.name ??
                  meta.best_strategy.none)
                : DASH
          )}
          {meta.sign_kinds.map(({ id, name, description }) =>
            row(
              <Hint text={description}>{name}</Hint>,
              ({ signals, warnings }) =>
                signsOf(id, id === "good" ? signals : warnings),
              id
            )
          )}
          {row(meta.explanation.outlook, ({ outlook }) => outlook)}
          {row(
            <Hint text={meta.invalidation.description}>
              {meta.invalidation.name}
            </Hint>,
            (shown) =>
              shown.invalidation ? (
                <>
                  <span className="font-medium tabular-nums">
                    {formatPrice(shown.invalidation.price)}
                  </span>{" "}
                  ({shown.invalidation.name})
                </>
              ) : isRated(shown) ? (
                meta.invalidation.none
              ) : (
                DASH
              )
          )}
          {row("Market conditions", ({ marketScore, marketText }) =>
            marketScore === null ? (
              DASH
            ) : (
              <>
                <span className="font-medium tabular-nums">
                  {formatScore(marketScore)}
                </span>
                , {marketText}
              </>
            )
          )}
          {row(
            <Hint text={meta.quality.description}>
              {meta.explanation.company_quality}
            </Hint>,
            ({ quality }) =>
              quality === null ? (
                DASH
              ) : (
                <span className="font-medium tabular-nums">
                  {formatScore(quality)}
                </span>
              )
          )}
        </tbody>
      </table>
      {!now && (
        <p className="text-muted-foreground">
          The position is closed, so it is not compared with today.
        </p>
      )}
    </>
  )
}

/** A strategy rating with what it is made of, and whether the backtest confirms it. */
function RatingParts({
  name,
  rating,
  meta,
}: {
  name: string
  rating: ShownRating | undefined
  meta: Meta
}) {
  if (!rating) return DASH
  const { strategy, base, adjustment, final, color } = rating
  return (
    <span className="flex flex-wrap items-center gap-x-2 tabular-nums">
      <RatingChip label={name} value={final} color={color} />
      <span>
        base {formatPoints(base)},{" "}
        {adjustment === null
          ? "no written text"
          : `${meta.explanation.news_adjustment.name.toLowerCase()} ${formatAdjustment(adjustment)}, final ${formatPoints(final)}`}
      </span>
      <RatingCheckMark strategy={strategy} isShort />
    </span>
  )
}

function shownThen(snapshot: PurchaseSnapshot, meta: Meta): Shown {
  const { outlook, state, message } = snapshot
  const isRated = state === "rated"
  return {
    scan: <ScanOf date={snapshot.scan_date} message={message} />,
    ratings: snapshot.ratings,
    best: snapshot.best_strategy,
    signals: isRated ? snapshot.signals : null,
    warnings: snapshot.warnings,
    outlook: outlook ? (
      <OutlookLines
        text={outlook.text}
        baseRate={outlook.base_rate}
        isSample={outlook.is_sample}
        asOf={outlook.as_of}
        mark={<LogSourceTag source={outlook.source} />}
        meta={meta}
      />
    ) : (
      DASH
    ),
    invalidation: snapshot.invalidation,
    marketScore: snapshot.market_score,
    marketText: snapshot.market_text,
    quality: snapshot.quality,
  }
}

/** What the newest scan has; null for a closed position, for which the API gives no ratings. */
function useShownNow(position: Position, meta: Meta): Shown | null {
  const { data: scan } = useLatestScan()
  const now = position.ratings_now
  if (!now) return null
  const row = scan?.rows.find(({ ticker }) => ticker === position.ticker)
  return {
    scan: <ScanOf date={now.scan_date} message={now.message} />,
    ratings: now.ratings,
    best: now.best_strategy,
    signals: row?.signals ?? null,
    warnings: row?.warnings ?? null,
    outlook:
      row && scan ? (
        <OutlookNow
          ticker={position.ticker}
          scanDate={scan.scan_date}
          meta={meta}
        />
      ) : (
        DASH
      ),
    invalidation: row?.invalidation ?? null,
    marketScore: scan?.market.score ?? null,
    marketText: scan?.market.text ?? null,
    quality: row?.quality?.rating ?? null,
  }
}

function ScanOf({
  date,
  message,
}: {
  date: string | null
  message: string | null
}) {
  return (
    <>
      {date !== null && <DateText date={date} />}
      {message !== null && (
        <span className={cn("font-medium", date !== null && "block")}>
          {message}
        </span>
      )}
    </>
  )
}
