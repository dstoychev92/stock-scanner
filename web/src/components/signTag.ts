import type { SignalInfo } from "@/api/types"
import { cn } from "@/lib/utils"

/** The colours of what warns, for the badges and for the mark of a report soon. */
export const WARNING_COLORS = "bg-sign-warning text-sign-warning-foreground"

/** How the badge of a sign looks. The widths are those that `SignalTags` counts with. */
export function signTag(kind: SignalInfo["kind"], isActive = true): string {
  return cn(
    "inline-flex shrink-0 items-center justify-center gap-0.5 rounded-xs text-[11px] leading-4 tabular-nums",
    kind === "warning" ? "w-7" : "w-5",
    !isActive
      ? "bg-muted text-muted-foreground"
      : kind === "warning"
        ? WARNING_COLORS
        : "bg-sign-good text-sign-good-foreground"
  )
}
