import type { Meta, Rating, ScanRow } from "@/api/types"
import { Hint } from "@/components/Hint"
import { RatingCheckMark } from "@/features/backtest/RatingCheckMark"
import { formatPoints, formatWeight } from "@/lib/format"

import { InvalidationLevel } from "./InvalidationLevel"
import { RatingWithChange } from "./RatingWithChange"
import { SelectedRowContext } from "./selectedRow"

interface BuyRatingsProps {
  row: ScanRow
  meta: Meta
  /** The sessions that the changes are over. */
  sessions: number
  /** Whether to show the level at which the setup fails. */
  withInvalidation: boolean
}

/** Both buy ratings of a stock with their parts. */
export function BuyRatings({
  row,
  meta,
  sessions,
  withInvalidation,
}: BuyRatingsProps) {
  const { buy_rating: buy, variants } = meta
  return (
    <section aria-label="Ratings" className="flex flex-col gap-1.5">
      <h3 className="font-semibold">Ratings</h3>
      {/* The chips in the panel are tab stops, like those of the selected row. */}
      <SelectedRowContext value>
        {variants.map(({ id, name, description }) => (
          <div key={id}>
            <div className="flex items-center gap-x-2">
              <span className="w-19 shrink-0">
                <Hint text={description}>{name}</Hint>
              </span>
              <RatingWithChange
                label={name}
                rating={row.ratings[id]}
                sessions={sessions}
                meta={meta}
                timingOnlyReason={row.timing_only_reason}
              />
              <span className="ml-auto">
                <RatingCheckMark variant={id} />
              </span>
            </div>
            <BuyRatingSum
              rating={row.ratings[id]}
              quality={row.quality?.rating ?? null}
              timingOnlyReason={row.timing_only_reason}
              meta={meta}
            />
          </div>
        ))}
      </SelectedRowContext>
      <p className="text-xs text-muted-foreground">
        <Hint text={buy.description}>{buy.name}</Hint> with its{" "}
        <Hint text={buy.change}>change</Hint> over {sessions} sessions.
      </p>
      {withInvalidation && (
        <InvalidationLevel level={row.invalidation} meta={meta} />
      )}
    </section>
  )
}

interface BuyRatingSumProps {
  rating: Rating
  quality: number | null
  timingOnlyReason: string | null
  meta: Meta
}

/** One line: the buy rating as the sum of the points from timing and from quality. */
function BuyRatingSum({
  rating,
  quality,
  timingOnlyReason,
  meta,
}: BuyRatingSumProps) {
  const { timing_points: timing, quality_points: fromQuality } = rating
  const { buy_rating: buy } = meta
  let sum = `= timing ${formatPoints(rating.timing)} alone. ${timingOnlyReason ?? ""}`
  if (!rating.timing_only) {
    sum =
      timing === null || fromQuality === null || quality === null
        ? ". Its parts were not stored with this scan."
        : `= ${formatPoints(timing)} from timing (${formatWeight(buy.timing_weight)} of ` +
          `${formatPoints(rating.timing)}) + ${formatPoints(fromQuality)} from quality ` +
          `(${formatWeight(buy.quality_weight)} of ${formatPoints(quality)})`
  }
  return (
    <p className="text-xs tabular-nums">
      <span className="font-medium">{formatPoints(rating.buy)}</span> {sum}
    </p>
  )
}
