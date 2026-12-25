import type { CalibrationBand } from "@/api/types"

/** From 0 to 100%: the stated band in grey, and a line at the share that came true. */
export function CalibrationBar({
  band,
}: {
  band: Pick<CalibrationBand, "lower" | "upper" | "true_share">
}) {
  const { lower, upper, true_share: share } = band
  if (share === null) return null
  return (
    // The numbers beside it say the same.
    <span aria-hidden className="relative block h-3.5 w-full bg-muted">
      <span
        className="absolute inset-y-0 bg-muted-foreground/40"
        style={{ left: `${lower}%`, width: `${upper - lower}%` }}
      />
      <span
        className="absolute inset-y-0 w-0.75 -translate-x-1/2 bg-above"
        style={{ left: `${100 * share}%` }}
      />
    </span>
  )
}
