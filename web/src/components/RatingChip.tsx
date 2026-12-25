import { DASH, formatScore, UNKNOWN } from "@/lib/format"
import { cn } from "@/lib/utils"

interface RatingChipProps {
  /** Which rating it is, for screen readers and the tooltip: "Long-term". */
  label: string
  value: number | null
  /** The colour that the API sends with the value; never computed here. */
  color: string | null
  /** Set for a rating without company quality: marked with an "S" and a dashed line. */
  isSignsOnly?: boolean
  className?: string
}

/** A rating from 0 to 100: its number on its colour. */
export function RatingChip({
  label,
  value,
  color,
  isSignsOnly = false,
  className,
}: RatingChipProps) {
  const number =
    value === null
      ? `${label}: ${UNKNOWN}`
      : `${label}: ${formatScore(value)} of 100`
  const text = isSignsOnly ? `${number}, signs only` : number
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
        isSignsOnly &&
          "gap-1 outline-1 -outline-offset-2 outline-chip-foreground outline-dashed",
        className
      )}
      style={color === null ? undefined : { backgroundColor: color }}
    >
      {value === null ? DASH : formatScore(value)}
      {isSignsOnly && <span className="text-[10px]">S</span>}
    </span>
  )
}
