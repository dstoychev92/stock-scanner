import { useContext } from "react"

import type { ListOrder, Meta, ScanRow } from "@/api/types"
import { RatingCheckMark } from "@/features/backtest/RatingCheckMark"
import { DASH } from "@/lib/format"

import { CurrentRowContext } from "./currentRow"
import { StrategyChip } from "./StrategyChip"

interface StrategyCellProps {
  row: ScanRow
  order: ListOrder
  meta: Meta
}

/**
 * The one rating in a table row, the one that the list is ranked by: that of the strategy that
 * fits the stock best, or of the strategy that all are ordered by. A dash if none fits.
 */
export function StrategyCell({ row, order, meta }: StrategyCellProps) {
  const isInCurrentRow = useContext(CurrentRowContext)
  const id = order === "best" ? row.best.strategy : order
  const strategy = meta.strategies.find((entry) => entry.id === id)
  if (!strategy) {
    const { none } = meta.best_strategy
    return (
      <span
        role="img"
        aria-label={none}
        title={none}
        className="text-muted-foreground"
      >
        {DASH}
      </span>
    )
  }
  return (
    <span className="flex items-center gap-1.5">
      <span className="w-22 shrink-0 whitespace-nowrap">{strategy.name}</span>
      <span className="flex w-11 shrink-0">
        <StrategyChip
          label={strategy.name}
          rating={row.ratings[strategy.id]}
          meta={meta}
          noQualityReason={row.no_quality_reason}
        />
      </span>
      <RatingCheckMark
        strategy={strategy.id}
        isShort
        tabIndex={isInCurrentRow ? 0 : -1}
      />
    </span>
  )
}
