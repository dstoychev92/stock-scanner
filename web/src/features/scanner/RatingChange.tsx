import type { Rating } from "@/api/types"
import { formatChange, UNKNOWN } from "@/lib/format"

interface RatingChangeProps {
  rating: Rating
  /** The sessions that the change is over. */
  sessions: number
}

/** How much a rating changed lately. */
export function RatingChange({ rating, sessions }: RatingChangeProps) {
  const change =
    rating.rating_change === null ? UNKNOWN : formatChange(rating.rating_change)
  const text = `change over ${sessions} sessions: ${change}`
  return (
    <span
      role="img"
      aria-label={text}
      title={text}
      className="w-9 shrink-0 text-right text-xs text-muted-foreground tabular-nums"
    >
      {formatChange(rating.rating_change)}
    </span>
  )
}
