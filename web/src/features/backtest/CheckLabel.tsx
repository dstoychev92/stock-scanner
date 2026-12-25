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
  canWrap = false,
}: {
  check: RatingCheck
  /** Whether it may take two short lines where there is little room. */
  canWrap?: boolean
  /** For the words, not the icon. */
  className?: string
}) {
  const Icon = ICONS[check.outcome]
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1",
        canWrap ? "leading-3.5" : "whitespace-nowrap"
      )}
    >
      <Icon aria-hidden className="size-3.5 shrink-0" />
      <span className={className}>{check.label}</span>
    </span>
  )
}
