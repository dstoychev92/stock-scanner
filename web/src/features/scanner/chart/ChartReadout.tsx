import type { Chart, Meta, PlanLevel } from "@/api/types"
import { formatPrice, formatSessionDate, formatVolume } from "@/lib/format"

import type { ChartColors } from "./chartColors"
import { LEVEL_STYLES } from "./drawChart"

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
      <dl className="flex flex-wrap gap-x-2 tabular-nums">
        {prices.map(([name, value]) => (
          <Value key={name} name={name} value={formatPrice(value)} />
        ))}
        <Value name="Volume" value={formatVolume(bar.volume)} />
      </dl>
      <dl className="flex flex-wrap gap-x-2 tabular-nums">
        {chart.averages.map(({ name, values }, line) => (
          <Value
            key={name}
            name={name}
            value={formatPrice(values[position] ?? null)}
            line={{ color: colors.averages[line % colors.averages.length] }}
          />
        ))}
      </dl>
    </div>
  )
}

interface ChartLevelsProps {
  chart: Chart
  planLevels: PlanLevel[]
  meta: Meta
  colors: ChartColors
}

/** Names the price levels of the chart, which are the same for every bar. */
export function ChartLevels({
  chart,
  planLevels,
  meta,
  colors,
}: ChartLevelsProps) {
  const levels = Object.entries(chart.levels).map(([id, price], position) => ({
    id,
    name: meta.details.find((detail) => detail.id === id)?.name ?? id,
    price,
    dashes: LEVEL_STYLES[position % LEVEL_STYLES.length]?.dashes,
  }))
  if (levels.every(({ price }) => price === null) && planLevels.length === 0) {
    return null
  }
  return (
    <div role="group" aria-label="Price levels" className="text-xs">
      <dl className="flex flex-wrap gap-x-2 tabular-nums">
        {levels
          .filter(({ price }) => price !== null)
          .map(({ id, name, price, dashes }) => (
            <Value
              key={id}
              name={name}
              value={formatPrice(price)}
              line={{ color: colors.level, dashes }}
            />
          ))}
        {planLevels.map(({ id, name, price }) => (
          <Value
            key={id}
            name={name}
            value={formatPrice(price)}
            line={{ color: colors.plan }}
          />
        ))}
      </dl>
    </div>
  )
}

interface ValueProps {
  name: string
  value: string
  /** How its line in the chart looks; `dashes` as in SVG. */
  line?: { color?: string; dashes?: string }
}

function Value({ name, value, line }: ValueProps) {
  return (
    <div className="flex items-center gap-1">
      {line && (
        <svg aria-hidden className="h-0.5 w-4.5 shrink-0">
          <line
            x2="100%"
            y1="50%"
            y2="50%"
            stroke={line.color}
            strokeWidth={line.dashes ? 1 : 2}
            strokeDasharray={line.dashes}
          />
        </svg>
      )}
      <dt className="text-muted-foreground">{name}</dt>
      <dd>{value}</dd>
    </div>
  )
}
