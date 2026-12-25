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
  /** Why there is no quality rating; null if there is one. */
  noQualityReason: string | null
}

/** A rating on its chip, and how much it changed lately. */
export function RatingWithChange({
  label,
  rating,
  sessions,
  meta,
  noQualityReason,
}: RatingWithChangeProps) {
  const change =
    rating.rating_change === null ? UNKNOWN : formatChange(rating.rating_change)
  const text = `change over ${sessions} sessions: ${change}`
  const chip = (
    <RatingChip
      label={label}
      value={rating.rating}
      color={rating.color}
      isSignsOnly={rating.signs_only}
    />
  )
  return (
    <span className="inline-flex items-center gap-1.5">
      {rating.signs_only ? (
        <RowHint
          className="inline-flex"
          text={
            <span>
              <strong>{meta.rating.signs_only.name}.</strong> {noQualityReason}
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
        className="w-9 text-right text-xs text-muted-foreground tabular-nums"
      >
        {formatChange(rating.rating_change)}
      </span>
    </span>
  )
}
