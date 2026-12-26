import { useContext } from "react"
import { Link } from "react-router"

import { positionPath } from "@/app/sections"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { CurrentRowContext } from "@/features/scanner/currentRow"
import { formatDate } from "@/lib/format"

import { useOpenPosition } from "./useOpenPosition"

/**
 * The mark of a stock with an open position, which leads to it; nothing for all others. Filled,
 * unlike the marks of a text and of a report.
 */
export function HeldTag({ ticker }: { ticker: string }) {
  const position = useOpenPosition(ticker)
  const isInCurrentRow = useContext(CurrentRowContext)
  if (!position) return null
  const since = `Held since ${formatDate(position.opened_on)}`
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Link
          to={positionPath(position.id)}
          aria-label={`${since}: open the position in ${ticker}`}
          tabIndex={isInCurrentRow ? 0 : -1}
          className="shrink-0 rounded-xs bg-foreground px-1 text-[10px] leading-3.5 font-semibold text-background hover:underline"
        >
          held
        </Link>
      </TooltipTrigger>
      <TooltipContent>{since}. Open the position.</TooltipContent>
    </Tooltip>
  )
}
