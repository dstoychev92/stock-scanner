import type { Rating } from "@/api/types"
import { cn } from "@/lib/utils"

interface RatingBarProps {
  rating: Rating
  /** The rating from which on a strategy fits, marked by a line. */
  minimum: number
  isWeak: boolean
}

/** A strategy rating as a bar from 0 to 100, beside its number. */
export function RatingBar({ rating, minimum, isWeak }: RatingBarProps) {
  return (
    <span
      aria-hidden
      className="relative block h-2 min-w-16 flex-1 rounded-xs bg-muted"
    >
      <span
        className={cn("block h-full rounded-xs", isWeak && "opacity-50")}
        style={{ width: `${rating.rating}%`, backgroundColor: rating.color }}
      />
      <span
        className="absolute -inset-y-1 w-px bg-foreground"
        style={{ left: `${minimum}%` }}
      />
    </span>
  )
}
