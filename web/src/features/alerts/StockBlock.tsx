import { Link } from "react-router"

import type { Alert } from "@/api/types"
import { positionPath } from "@/app/sections"
import { ScannerLink } from "@/features/scanner/ScannerLink"

import { AlertItem } from "./AlertItem"
import { LevelTag } from "./LevelTag"
import { NotCheckedLines } from "./NotCheckedLines"
import type { StockAlerts } from "./stocks"

interface StockBlockProps {
  stock: StockAlerts
  /** Those that the filters let through. */
  alerts: Alert[]
}

/** A held stock with its alerts, and what could not be checked for it. */
export function StockBlock({ stock, alerts }: StockBlockProps) {
  const { ticker, name, positionId, notChecked } = stock
  const highest = stock.alerts[0]?.level
  return (
    <section
      aria-label={ticker}
      className="grid grid-cols-[11rem_minmax(0,1fr)] gap-x-4 py-2"
    >
      <div className="flex flex-col items-start gap-0.5 py-2">
        <h3 className="flex items-center gap-2">
          <span className="text-sm font-semibold">{ticker}</span>
          {highest && (
            <LevelTag
              level={highest}
              isQuiet={stock.alerts.every(({ seen_at: at }) => at !== null)}
            />
          )}
        </h3>
        {name !== ticker && (
          <p className="max-w-full truncate text-xs" title={name}>
            {name}
          </p>
        )}
        <p className="flex flex-col text-xs">
          {positionId !== null && (
            <Link
              to={positionPath(positionId)}
              className="underline underline-offset-2"
            >
              Open the position
            </Link>
          )}
          <ScannerLink ticker={ticker} />
        </p>
      </div>
      <div className="flex min-w-0 flex-col gap-1">
        <ul aria-label={`Alerts of ${ticker}`} className="divide-y">
          {alerts.map((alert) => (
            <AlertItem key={alert.id} alert={alert} />
          ))}
        </ul>
        <NotCheckedLines entries={notChecked} />
      </div>
    </section>
  )
}
