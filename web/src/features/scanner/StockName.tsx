interface StockNameProps {
  ticker: string
  name: string
}

/** A ticker with the company name beside it, or under it in a narrow table. */
export function StockName({ ticker, name }: StockNameProps) {
  return (
    <div
      className="flex flex-col @5xl:flex-row @5xl:items-baseline @5xl:gap-2"
      title={`${ticker}: ${name}`}
    >
      <span className="shrink-0 leading-4 font-semibold">{ticker}</span>
      <span className="truncate text-[11px] leading-4 text-muted-foreground @5xl:text-xs">
        {name}
      </span>
    </div>
  )
}
