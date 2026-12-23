import type { Chart } from "@/api/types"
import { formatPrice, formatSessionDate, formatVolume } from "@/lib/format"

import type { ChartColors } from "./chartColors"

interface ChartReadoutProps {
  chart: Chart
  /** The bar to describe; the last one if null. */
  index: number | null
  colors: ChartColors
}

/** The numbers of one bar. It also names the lines of the moving averages. */
export function ChartReadout({ chart, index, colors }: ChartReadoutProps) {
  const lastIndex = chart.bars.length - 1
  const position = index !== null && index <= lastIndex ? index : lastIndex
  const bar = chart.bars[position]
  if (!bar) return null
  const prices = [
    ["Open", bar.open],
    ["High", bar.high],
    ["Low", bar.low],
    ["Close", bar.close],
  ] as const
  return (
    <div role="group" aria-label="Values of a bar" className="text-xs">
      <p className="font-medium">
        {chart.interval === "week" && "Week to "}
        <time dateTime={bar.date}>{formatSessionDate(bar.date)}</time>
      </p>
      <dl className="flex flex-wrap gap-x-3 tabular-nums">
        {prices.map(([name, value]) => (
          <Value key={name} name={name} value={formatPrice(value)} />
        ))}
        <Value name="Volume" value={formatVolume(bar.volume)} />
      </dl>
      <dl className="flex flex-wrap gap-x-3 tabular-nums">
        {chart.averages.map(({ name, values }, line) => (
          <Value
            key={name}
            name={name}
            value={formatPrice(values[position] ?? null)}
            color={colors.averages[line % colors.averages.length]}
          />
        ))}
      </dl>
    </div>
  )
}

interface ValueProps {
  name: string
  value: string
  /** The colour of its line in the chart. */
  color?: string
}

function Value({ name, value, color }: ValueProps) {
  return (
    <div className="flex items-center gap-1">
      {color && (
        <span
          aria-hidden
          className="h-0.5 w-3"
          style={{ backgroundColor: color }}
        />
      )}
      <dt className="text-muted-foreground">{name}</dt>
      <dd>{value}</dd>
    </div>
  )
}
