import type { Meta, Rating } from "@/api/types"
import { RatingChip } from "@/components/RatingChip"
import { formatChange, UNKNOWN } from "@/lib/format"

import { RowHint } from "./RowHint"

interface RatingWithChangeProps {
  /** The name of the rating. */
  label: string
  rating: Rating
  /** The sessions that the change is over. */
  sessions: number
  meta: Meta
}

/** A buy rating on its chip, and how much it changed lately. */
export function RatingWithChange({
  label,
  rating,
  sessions,
  meta,
}: RatingWithChangeProps) {
  const change =
    rating.buy_change === null ? UNKNOWN : formatChange(rating.buy_change)
  const text = `change over ${sessions} sessions: ${change}`
  const chip = (
    <RatingChip
      label={label}
      value={rating.buy}
      color={rating.color}
      isTimingOnly={rating.timing_only}
    />
  )
  const { timing_only: timingOnly } = meta.buy_rating
  return (
    <span className="inline-flex items-center gap-1.5">
      {rating.timing_only ? (
        <RowHint
          className="inline-flex"
          text={
            <span>
              <strong>{timingOnly.name}.</strong> {timingOnly.description}
            </span>
          }
        >
          {chip}
        </RowHint>
      ) : (
        chip
      )}
      <span
        role="img"
        aria-label={text}
        title={text}
        className="w-10 text-right text-xs text-muted-foreground tabular-nums"
      >
        {formatChange(rating.buy_change)}
      </span>
    </span>
  )
}
