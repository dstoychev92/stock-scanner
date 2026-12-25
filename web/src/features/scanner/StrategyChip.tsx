import type { Meta, Rating } from "@/api/types"
import { RatingChip } from "@/components/RatingChip"

import { RowHint } from "./RowHint"

interface StrategyChipProps {
  /** The name of the rating. */
  label: string
  rating: Rating
  /** The rating as it is written; without it as a whole number. */
  text?: string
  meta: Meta
  /** Why there is no quality rating; null if there is one. */
  noQualityReason: string | null
}

/** A strategy rating on its colour. One that lacks company quality says why. */
export function StrategyChip({
  label,
  rating,
  text,
  meta,
  noQualityReason,
}: StrategyChipProps) {
  const chip = (
    <RatingChip
      label={label}
      value={rating.rating}
      text={text}
      color={rating.color}
      isSignsOnly={rating.signs_only}
    />
  )
  if (!rating.signs_only) return chip
  return (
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
  )
}
