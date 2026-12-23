import { Check, CircleHelp, TriangleAlert } from "lucide-react"

import type { RatingCheck } from "@/api/types"

const ICONS = {
  confirmed: Check,
  not_confirmed: TriangleAlert,
  unknown: CircleHelp,
}

/** Whether the backtest confirms a rating, in a few words. */
export function CheckLabel({
  check,
  className,
}: {
  check: RatingCheck
  /** For the words, not the icon. */
  className?: string
}) {
  const Icon = ICONS[check.outcome]
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap">
      <Icon aria-hidden className="size-3.5 shrink-0" />
      <span className={className}>{check.label}</span>
    </span>
  )
}
