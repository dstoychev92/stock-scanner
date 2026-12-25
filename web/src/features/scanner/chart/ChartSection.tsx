import { lazy, type ReactNode, Suspense, useState } from "react"

import { ApiError } from "@/api/client"
import { useChart } from "@/api/queries"
import type { ChartRange, Meta, PlanLevel } from "@/api/types"
import { Choice } from "@/components/Choice"
import { Button } from "@/components/ui/button"
import { useSettledValue } from "@/lib/useSettledValue"

// The chart library is large and only needed once a stock is selected.
const PriceChart = lazy(async () => ({
  default: (await import("./PriceChart")).PriceChart,
}))

const DEFAULT_RANGE: ChartRange = "1y"
// Going through the table with the arrow keys must not load a chart for every row.
const TICKER_DELAY_MS = 200

interface ChartSectionProps {
  ticker: string
  meta: Meta
  /** The prices of a plan, to draw as lines. */
  planLevels?: PlanLevel[]
}

/** The price chart of a stock with the choice of its range. */
export function ChartSection({ ticker, meta, planLevels }: ChartSectionProps) {
  const [range, setRange] = useState<ChartRange>(DEFAULT_RANGE)
  const settledTicker = useSettledValue(ticker, TICKER_DELAY_MS)
  const query = useChart(settledTicker, range)
  const chart = settledTicker === ticker ? query.data : undefined

  let content
  if (chart && chart.bars.length > 0) {
    content = (
      <div aria-busy={query.isPlaceholderData}>
        <Suspense fallback={<Note>Loading the chart</Note>}>
          <PriceChart chart={chart} meta={meta} planLevels={planLevels} />
        </Suspense>
        <p className="text-xs text-muted-foreground">
          {chart.interval === "week" ? "Weekly" : "Daily"} bars; hollow ones
          closed at or above their open. Prices are adjusted for splits and
          dividends.
        </p>
        {/* The notice and the link that the licence of the chart library asks for. */}
        <p className="text-xs text-muted-foreground">
          <a
            href="https://www.tradingview.com/"
            target="_blank"
            rel="noreferrer"
            className="underline underline-offset-2 hover:text-foreground"
          >
            TradingView Lightweight Charts™
          </a>{" "}
          © 2025 TradingView, Inc.
        </p>
      </div>
    )
  } else if (chart || isNotFound(query.error)) {
    content = <Note>There are no prices to draw for {ticker}.</Note>
  } else if (query.error && settledTicker === ticker) {
    content = (
      <Note isError>
        The chart could not be loaded. {query.error.message}
        <Button
          size="sm"
          variant="outline"
          onClick={() => void query.refetch()}
        >
          Try again
        </Button>
      </Note>
    )
  } else {
    content = <Note>Loading the chart</Note>
  }

  return (
    <section aria-label="Price chart" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">Price</h3>
        <Choice
          label="Range"
          options={meta.chart_ranges}
          value={range}
          onChange={setRange}
        />
      </div>
      {content}
    </section>
  )
}

function isNotFound(error: Error | null): boolean {
  return error instanceof ApiError && error.status === 404
}

interface NoteProps {
  children: ReactNode
  isError?: boolean
}

/** Takes the place of the chart, at about its height so that nothing jumps. */
function Note({ children, isError = false }: NoteProps) {
  return (
    <div
      role={isError ? "alert" : "status"}
      className="flex h-135 flex-col items-center justify-center gap-2 border text-center text-muted-foreground"
    >
      {children}
    </div>
  )
}
