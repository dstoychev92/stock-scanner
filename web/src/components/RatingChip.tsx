import { DASH, formatScore, UNKNOWN } from "@/lib/format"
import { cn } from "@/lib/utils"

interface RatingChipProps {
  /** Which rating it is, for screen readers and the tooltip: "All groups". */
  label: string
  value: number | null
  /** The colour that the API sends with the value; never computed here. */
  color: string | null
  /** Set for a rating without company quality: marked with a "T" and a dashed line. */
  isTimingOnly?: boolean
  className?: string
}

/** A rating from 0 to 100: its number on its colour. */
export function RatingChip({
  label,
  value,
  color,
  isTimingOnly = false,
  className,
}: RatingChipProps) {
  const number =
    value === null
      ? `${label}: ${UNKNOWN}`
      : `${label}: ${formatScore(value)} of 100`
  const text = isTimingOnly ? `${number}, timing only` : number
  return (
    <span
      role="img"
      aria-label={text}
      title={text}
      className={cn(
        "inline-flex h-5 min-w-8 items-center justify-center rounded-sm px-1.5 text-xs font-semibold tabular-nums",
        color === null
          ? "bg-muted text-muted-foreground"
          : "text-chip-foreground",
        isTimingOnly &&
          "gap-1 outline-1 -outline-offset-2 outline-chip-foreground outline-dashed",
        className
      )}
      style={color === null ? undefined : { backgroundColor: color }}
    >
      {value === null ? DASH : formatScore(value)}
      {isTimingOnly && <span className="text-[10px]">T</span>}
    </span>
  )
}
