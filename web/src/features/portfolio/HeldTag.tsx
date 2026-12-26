import { useContext } from "react"
import { Link } from "react-router"

import { alertsPath, positionPath } from "@/app/sections"
import { WarningMark } from "@/components/SignBadge"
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
 * unlike the marks of a text and of a report. A triangle after it leads to the alerts of the stock,
 * if a serious one is not marked as seen.
 */
export function HeldTag({ ticker }: { ticker: string }) {
  const position = useOpenPosition(ticker)
  const isInCurrentRow = useContext(CurrentRowContext)
  if (!position) return null
  const since = `Held since ${formatDate(position.opened_on)}`
  const tabIndex = isInCurrentRow ? 0 : -1
  const hasNewSerious = position.alerts.some(
    ({ level, is_seen: isSeen }) => level === "serious" && !isSeen
  )
  return (
    <>
      <Tooltip>
        <TooltipTrigger asChild>
          <Link
            to={positionPath(position.id)}
            aria-label={`${since}: open the position in ${ticker}`}
            tabIndex={tabIndex}
            className="shrink-0 rounded-xs bg-foreground px-1 text-[10px] leading-3.5 font-semibold text-background hover:underline"
          >
            held
          </Link>
        </TooltipTrigger>
        <TooltipContent>{since}. Open the position.</TooltipContent>
      </Tooltip>
      {hasNewSerious && (
        <Tooltip>
          <TooltipTrigger asChild>
            <Link
              to={alertsPath(ticker)}
              aria-label={`${ticker} has alerts: open them`}
              tabIndex={tabIndex}
              className="-mx-1 shrink-0 self-center rounded-xs p-0.5 text-sign-warning-foreground"
            >
              <WarningMark />
            </Link>
          </TooltipTrigger>
          <TooltipContent>Has alerts. Open them.</TooltipContent>
        </Tooltip>
      )}
    </>
  )
}
