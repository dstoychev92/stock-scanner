import type { Meta, Scan, ScanRow, Strategy } from "@/api/types"
import { Hint } from "@/components/Hint"

import { CurrentRowContext } from "./currentRow"
import { InvalidationLevel } from "./InvalidationLevel"
import { StrategyLines } from "./StrategyLines"

interface StrategyRatingsProps {
  row: ScanRow
  scan: Scan
  meta: Meta
  /** Whether to show the level at which the setup fails. */
  withInvalidation: boolean
  /** Shows the plan of a strategy. */
  onOpenPlan: (strategy: Strategy) => void
}

/** The strategy that fits a stock best, and all strategy ratings with their parts. */
export function StrategyRatings({
  row,
  scan,
  meta,
  withInvalidation,
  onOpenPlan,
}: StrategyRatingsProps) {
  const { best_strategy: best, rating: texts, strategies } = meta
  const fitting = strategies.find(({ id }) => id === row.best.strategy)
  return (
    <section aria-label="Ratings" className="flex flex-col gap-1.5">
      <h3 className="font-semibold">Ratings</h3>
      <p>
        <Hint text={best.description}>{best.name}</Hint>:{" "}
        {fitting?.name ?? best.none}
      </p>
      {/* In the panel everything is a tab stop, as in the current row of the table. */}
      <CurrentRowContext value>
        <StrategyLines
          row={row}
          scan={scan}
          meta={meta}
          onOpenPlan={onOpenPlan}
        />
      </CurrentRowContext>
      <p className="text-xs text-muted-foreground">
        <Hint text={texts.description}>What a rating says</Hint>,{" "}
        <Hint text={texts.parts}>its parts</Hint> and its{" "}
        <Hint text={texts.change}>change</Hint> over {scan.change_sessions}{" "}
        sessions.
      </p>
      {withInvalidation && (
        <InvalidationLevel level={row.invalidation} meta={meta} />
      )}
    </section>
  )
}
