import { useEffect, useMemo, useRef, useState } from "react"

import type { Chart, Meta } from "@/api/types"
import { useMediaQuery } from "@/lib/useMediaQuery"

import { DARK, LIGHT } from "./chartColors"
import { ChartReadout } from "./ChartReadout"
import { drawChart } from "./drawChart"

interface PriceChartProps {
  chart: Chart
  meta: Meta
}

/** Candles with moving averages, price levels and volume, and the numbers of one bar. */
export function PriceChart({ chart, meta }: PriceChartProps) {
  const colors = useMediaQuery("(prefers-color-scheme: dark)") ? DARK : LIGHT
  const elementRef = useRef<HTMLDivElement>(null)
  const [hovered, setHovered] = useState<number | null>(null)
  const levelNames = useMemo(
    () => new Map(meta.details.map(({ id, name }) => [id, name])),
    [meta]
  )

  useEffect(() => {
    if (!elementRef.current) return
    const api = drawChart(elementRef.current, {
      chart,
      colors,
      levelNames,
      onHover: setHovered,
    })
    return () => {
      api.remove()
      setHovered(null)
    }
  }, [chart, colors, levelNames])

  return (
    <>
      <ChartReadout chart={chart} index={hovered} colors={colors} />
      <div
        ref={elementRef}
        role="img"
        aria-label={`Price chart of ${chart.ticker}`}
        className="h-80"
      />
    </>
  )
}
