import { useEffect, useRef, useState } from "react"

import type { Chart, Meta, PlanLevel } from "@/api/types"
import { useMediaQuery } from "@/lib/useMediaQuery"

import { DARK, LIGHT } from "./chartColors"
import { ChartLevels, ChartReadout } from "./ChartReadout"
import { drawChart } from "./drawChart"

interface PriceChartProps {
  chart: Chart
  meta: Meta
  /** Must stay the same between renders. */
  planLevels?: PlanLevel[]
}

const NO_LEVELS: PlanLevel[] = []

/** Candles with moving averages, price levels and volume, and the numbers of one bar. */
export function PriceChart({
  chart,
  meta,
  planLevels = NO_LEVELS,
}: PriceChartProps) {
  const colors = useMediaQuery("(prefers-color-scheme: dark)") ? DARK : LIGHT
  const elementRef = useRef<HTMLDivElement>(null)
  const [hovered, setHovered] = useState<number | null>(null)

  useEffect(() => {
    if (!elementRef.current) return
    const api = drawChart(elementRef.current, {
      chart,
      planLevels,
      colors,
      onHover: setHovered,
    })
    return () => {
      api.remove()
      setHovered(null)
    }
  }, [chart, planLevels, colors])

  return (
    <>
      <ChartReadout chart={chart} index={hovered} colors={colors} />
      <ChartLevels
        chart={chart}
        planLevels={planLevels}
        meta={meta}
        colors={colors}
      />
      <div
        ref={elementRef}
        role="img"
        aria-label={`Price chart of ${chart.ticker}`}
        // As wide as the panel, whose padding is 3.
        className="-mx-3 mt-1 h-110"
      />
    </>
  )
}
