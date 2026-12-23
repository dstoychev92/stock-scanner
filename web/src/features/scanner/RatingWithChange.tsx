import type { Rating } from "@/api/types"
import { RatingChip } from "@/components/RatingChip"
import { formatChange, UNKNOWN } from "@/lib/format"

interface RatingWithChangeProps {
  /** The name of the rating. */
  label: string
  rating: Rating
  /** The sessions that the change is over. */
  sessions: number
}

/** A rating on its chip, and how much it changed lately if the table has room for it. */
export function RatingWithChange({
  label,
  rating,
  sessions,
}: RatingWithChangeProps) {
  const change =
    rating.buy_change === null ? UNKNOWN : formatChange(rating.buy_change)
  const text = `change over ${sessions} sessions: ${change}`
  return (
    <span className="inline-flex items-center gap-1.5">
      <RatingChip label={label} value={rating.buy} color={rating.color} />
      <span
        role="img"
        aria-label={text}
        title={text}
        className="w-10 text-right text-xs text-muted-foreground tabular-nums @max-md:hidden"
      >
        {formatChange(rating.buy_change)}
      </span>
    </span>
  )
}
