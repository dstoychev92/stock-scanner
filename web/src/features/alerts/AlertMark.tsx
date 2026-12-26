import { Link } from "react-router"

import type { AlertShort } from "@/api/types"
import { alertsPath } from "@/app/sections"
import { formatCount } from "@/lib/format"
import { cn } from "@/lib/utils"

import { LevelTag } from "./LevelTag"
import { UnseenDot } from "./UnseenDot"

interface AlertMarkProps {
  ticker: string
  /** The current ones, the most serious first. */
  alerts: AlertShort[]
}

/** The highest level and the number of the alerts of a position, which leads to them. */
export function AlertMark({ ticker, alerts }: AlertMarkProps) {
  const [first] = alerts
  if (!first) return null
  const { level } = first
  const isUnseen = (alert: AlertShort) => !alert.is_seen
  const hasUnseen = alerts.some(isUnseen)
  return (
    <Link
      to={alertsPath(ticker)}
      className={cn(
        "mt-0.5 flex w-fit items-center gap-1 text-xs whitespace-nowrap underline-offset-2 hover:underline",
        !hasUnseen && "text-muted-foreground"
      )}
    >
      <LevelTag
        level={level}
        isQuiet={
          !alerts.some((alert) => alert.level === level && isUnseen(alert))
        }
      />
      {formatCount(alerts.length)} {alerts.length === 1 ? "alert" : "alerts"}
      {hasUnseen && <UnseenDot />}
    </Link>
  )
}
