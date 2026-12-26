import type { ReactNode } from "react"

interface StockNameProps {
  ticker: string
  name: string
  /** Beside the ticker. */
  mark?: ReactNode
  /** At the end of the line, never cut off. */
  flags?: ReactNode
}

/** A ticker with the company name beside it, cut off where the column ends. */
export function StockName({ ticker, name, mark, flags }: StockNameProps) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="shrink-0 font-semibold">{ticker}</span>
      {mark}
      <span
        className="truncate text-xs text-muted-foreground"
        title={`${ticker}: ${name}`}
      >
        {name}
      </span>
      {flags}
    </div>
  )
}
