import { useContext } from "react"

import type { Meta, Scan, ScanRow, Strategy } from "@/api/types"
import { RatingCheckMark } from "@/features/backtest/RatingCheckMark"
import { formatRating } from "@/lib/format"
import { cn } from "@/lib/utils"

import { CurrentRowContext } from "./currentRow"
import { reaches } from "./filterStocks"
import { RatingBar } from "./RatingBar"
import { RatingChange } from "./RatingChange"
import { RowButton } from "./RowButton"
import { RowHint } from "./RowHint"
import { StrategyChecklist } from "./StrategyChecklist"
import { StrategyChip } from "./StrategyChip"

interface StrategyLinesProps {
  row: ScanRow
  scan: Scan
  meta: Meta
  /** Opens the plan of a strategy in the details. */
  onOpenPlan: (strategy: Strategy) => void
}

/** All strategies with their ratings for a stock, in an expanded row and in the details. */
export function StrategyLines({
  row,
  scan,
  meta,
  onOpenPlan,
}: StrategyLinesProps) {
  return (
    <ul
      aria-label={`Strategies of ${row.ticker}`}
      className="@container divide-y"
    >
      {meta.strategies.map((strategy) => (
        <StrategyLine
          key={strategy.id}
          row={row}
          scan={scan}
          meta={meta}
          strategy={strategy}
          onOpenPlan={onOpenPlan}
        />
      ))}
    </ul>
  )
}

/** Where the parts of a line are: on one row if there is room, else on two or three. */
const LAYOUT = cn(
  "grid items-center gap-x-4 gap-y-1 py-1.5",
  "grid-cols-[minmax(0,1fr)_auto_auto] [grid-template-areas:'name_name_action'_'rating_mark_mark'_'signs_signs_signs']",
  "@4xl:grid-cols-[11.5rem_minmax(0,1fr)_18.5rem_5.5rem] @4xl:[grid-template-areas:'name_rating_mark_action'_'._signs_signs_signs']",
  "@7xl:grid-cols-[11.5rem_13rem_18.5rem_minmax(0,1fr)_5.5rem] @7xl:[grid-template-areas:'name_rating_mark_signs_action']"
)

function StrategyLine({
  row,
  scan,
  meta,
  strategy,
  onOpenPlan,
}: StrategyLinesProps & { strategy: Meta["strategies"][number] }) {
  const isInCurrentRow = useContext(CurrentRowContext)
  const { id, name, description, holding_time: holdingTime } = strategy
  const rating = row.ratings[id]
  const isBest = row.best.strategy === id
  const isFitting = reaches(rating.rating, scan.min_rating)
  const isWeak = !isFitting
  return (
    <li className={LAYOUT}>
      <div className="flex flex-wrap items-baseline gap-x-1.5 [grid-area:name] @4xl:flex-col">
        <span className="flex items-baseline gap-1.5 whitespace-nowrap">
          <RowHint
            text={`${description} Typical holding time: ${holdingTime}.`}
            className={cn(
              "underline decoration-dotted underline-offset-3",
              isWeak ? "text-muted-foreground" : "font-medium"
            )}
          >
            {name}
          </RowHint>
          {isBest && (
            <span className="border border-foreground/60 px-1 text-[11px] leading-4">
              fits best
            </span>
          )}
        </span>
        <span className="text-xs text-muted-foreground">
          <span className="@4xl:hidden">· </span>
          {holdingTime}
        </span>
      </div>
      <div className="flex items-center gap-2 [grid-area:rating]">
        <span className="flex w-10 shrink-0">
          <StrategyChip
            label={name}
            rating={rating}
            text={formatRating(rating.rating, scan.min_rating, isFitting)}
            meta={meta}
            noQualityReason={row.no_quality_reason}
          />
        </span>
        <RatingChange rating={rating} sessions={scan.change_sessions} />
        <RatingBar rating={rating} minimum={scan.min_rating} isWeak={isWeak} />
      </div>
      <div className="[grid-area:mark]">
        <RatingCheckMark strategy={id} tabIndex={isInCurrentRow ? 0 : -1} />
      </div>
      <div className="min-w-0 [grid-area:signs]">
        <StrategyChecklist
          row={row}
          rating={rating}
          strategy={strategy}
          meta={meta}
        />
      </div>
      <div className="justify-self-end [grid-area:action]">
        <RowButton
          variant="outline"
          aria-label={`How to act on ${row.ticker}: ${name}`}
          onClick={() => {
            onOpenPlan(id)
          }}
        >
          How to act
        </RowButton>
      </div>
    </li>
  )
}
