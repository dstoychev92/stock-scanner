import { DASH, formatGain, formatReturn } from "@/lib/format"
import { cn } from "@/lib/utils"

/** The colours of a gain and a loss, those of good signs and of warnings. The sign says it too. */
function colorOf(value: number): string {
  if (value > 0) return "text-sign-good-foreground"
  return value < 0 ? "text-sign-warning-foreground" : ""
}

interface GainProps {
  /** An amount of money; null if it is not known. */
  value: number | null
  /** The same as a fraction, on a second line. */
  fraction?: number | null
}

/** A result with its sign, in money and in percent. */
export function Gain({ value, fraction = null }: GainProps) {
  if (value === null)
    return <span className="text-muted-foreground">{DASH}</span>
  return (
    <span className={cn("tabular-nums", colorOf(value))}>
      {formatGain(value)}
      {fraction !== null && (
        <span className="block text-xs">{formatReturn(fraction)}</span>
      )}
    </span>
  )
}
