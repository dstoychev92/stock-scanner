import { Check, CircleHelp, TriangleAlert } from "lucide-react"

import type { RatingCheck } from "@/api/types"
import { cn } from "@/lib/utils"

const ICONS = {
  confirmed: Check,
  not_confirmed: TriangleAlert,
  unknown: CircleHelp,
}

/** Whether the backtest confirms a rating, in a few words. */
export function CheckLabel({
  check,
  className,
  canShrink = false,
}: {
  check: RatingCheck
  /** Whether only the icon is seen where the container around it is narrow. */
  canShrink?: boolean
  /** For the words, not the icon. */
  className?: string
}) {
  const Icon = ICONS[check.outcome]
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap">
      <Icon aria-hidden className="size-3.5 shrink-0" />
      <span className={cn(canShrink && "sr-only @4xl:not-sr-only", className)}>
        {check.label}
      </span>
    </span>
  )
}
