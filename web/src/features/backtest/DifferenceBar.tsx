import { cn } from "@/lib/utils"

import type { Scale } from "./scale"

interface DifferenceBarProps {
  value: number
  scale: Scale
  className?: string
}

/** A bar from the zero line, to the left for less and to the right for more. */
export function DifferenceBar({ value, scale, className }: DifferenceBarProps) {
  const { min, max } = scale
  const position = (at: number) =>
    max > min ? (100 * (at - min)) / (max - min) : 0
  const start = position(Math.min(value, 0))
  const end = position(Math.max(value, 0))
  return (
    // The number beside it says the same.
    <span aria-hidden className={cn("relative block", className)}>
      <span
        className={cn(
          "absolute inset-y-0.5",
          value < 0 ? "rounded-l-xs bg-below" : "rounded-r-xs bg-above"
        )}
        style={{ left: `${start}%`, width: `${end - start}%` }}
      />
      <span
        className="absolute inset-y-0 w-px bg-muted-foreground"
        style={{ left: `${position(0)}%` }}
      />
    </span>
  )
}
