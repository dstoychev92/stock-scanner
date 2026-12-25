import type { Meta, Scan, ScanRow, Strategy } from "@/api/types"
import { formatPoints } from "@/lib/format"

import { StrategyLines } from "./StrategyLines"

interface ExpandedRowProps {
  row: ScanRow
  scan: Scan
  meta: Meta
  /** Opens the details at the plan of a strategy. */
  onOpenPlan: (strategy: Strategy) => void
}

/** What a row of the table shows below itself: the ratings of all strategies side by side. */
export function ExpandedRow({ row, scan, meta, onOpenPlan }: ExpandedRowProps) {
  return (
    <div className="bg-muted/30 pt-0.5 pr-3 pb-2 pl-9">
      <StrategyLines
        row={row}
        scan={scan}
        meta={meta}
        onOpenPlan={onOpenPlan}
      />
      <p className="border-t pt-1.5 text-xs text-muted-foreground">
        {meta.rating.description} The line in each bar is at{" "}
        {formatPoints(scan.min_rating)}, from where on a strategy fits.
      </p>
    </div>
  )
}
