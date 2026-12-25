import type { Meta, Rating, ScanRow } from "@/api/types"
import { Hint } from "@/components/Hint"
import { RatingCheckMark } from "@/features/backtest/RatingCheckMark"
import { formatPoints } from "@/lib/format"

import { InvalidationLevel } from "./InvalidationLevel"
import { RatingWithChange } from "./RatingWithChange"
import { SelectedRowContext } from "./selectedRow"

interface StrategyRatingsProps {
  row: ScanRow
  meta: Meta
  /** The sessions that the changes are over. */
  sessions: number
  /** Whether to show the level at which the setup fails. */
  withInvalidation: boolean
}

/** The strategy that fits a stock best, and all strategy ratings with their parts. */
export function StrategyRatings({
  row,
  meta,
  sessions,
  withInvalidation,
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
      {/* The chips in the panel are tab stops, like those of the selected row. */}
      <SelectedRowContext value>
        {strategies.map((strategy) => (
          <div key={strategy.id}>
            <div className="flex items-center gap-x-2">
              <span className="w-22 shrink-0 whitespace-nowrap">
                <Hint
                  text={`${strategy.description} Typical holding time: ${strategy.holding_time}.`}
                >
                  {strategy.name}
                </Hint>
              </span>
              <RatingWithChange
                label={strategy.name}
                rating={row.ratings[strategy.id]}
                sessions={sessions}
                meta={meta}
                noQualityReason={row.no_quality_reason}
              />
              <span className="ml-auto">
                <RatingCheckMark strategy={strategy.id} />
              </span>
            </div>
            <RatingSum
              rating={row.ratings[strategy.id]}
              strategy={strategy}
              noQualityReason={row.no_quality_reason}
              meta={meta}
            />
          </div>
        ))}
      </SelectedRowContext>
      <p className="text-xs text-muted-foreground">
        <Hint text={texts.description}>What a rating says</Hint>,{" "}
        <Hint text={texts.parts}>its parts</Hint> and its{" "}
        <Hint text={texts.change}>change</Hint> over {sessions} sessions.
      </p>
      {withInvalidation && (
        <InvalidationLevel level={row.invalidation} meta={meta} />
      )}
    </section>
  )
}

interface RatingSumProps {
  rating: Rating
  strategy: Meta["strategies"][number]
  noQualityReason: string | null
  meta: Meta
}

/** One line: a rating as the sum of the points of its components and of company quality. */
function RatingSum({
  rating,
  strategy,
  noQualityReason,
  meta,
}: RatingSumProps) {
  const parts = strategy.components.flatMap(({ id, name }) => {
    const component = rating.components[id]
    // A component that was added to the settings after this scan has no points in it.
    return component ? [`${name} ${formatPoints(component.points)}`] : []
  })
  if (strategy.quality_weight > 0 && !rating.signs_only) {
    parts.push(`${meta.quality.name} ${formatPoints(rating.quality_points)}`)
  }
  return (
    <p className="text-xs tabular-nums">
      <span className="font-medium">{formatPoints(rating.rating)}</span> ={" "}
      {parts.join(" + ")}
      {rating.signs_only &&
        `. ${meta.rating.signs_only.name}. ${noQualityReason ?? ""}`}
    </p>
  )
}
