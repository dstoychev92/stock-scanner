import type { ReactNode } from "react"

interface StockNameProps {
  ticker: string
  name: string
  /** A flag at the end of the line, never cut off. */
  flag?: ReactNode
}

/** A ticker with the company name beside it, cut off where the column ends. */
export function StockName({ ticker, name, flag }: StockNameProps) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="shrink-0 font-semibold">{ticker}</span>
      <span
        className="truncate text-xs text-muted-foreground"
        title={`${ticker}: ${name}`}
      >
        {name}
      </span>
      {flag}
    </div>
  )
}
