interface StockNameProps {
  ticker: string
  name: string
}

/** A ticker with the company name beside it, cut off where the column ends. */
export function StockName({ ticker, name }: StockNameProps) {
  return (
    <div className="flex items-baseline gap-2" title={`${ticker}: ${name}`}>
      <span className="shrink-0 font-semibold">{ticker}</span>
      <span className="truncate text-xs text-muted-foreground">{name}</span>
    </div>
  )
}
