/** Draws a price chart with TradingView's Lightweight Charts. */

import {
  CandlestickSeries,
  createChart,
  CrosshairMode,
  HistogramSeries,
  type AutoscaleInfo,
  type IChartApi,
  LineSeries,
  LineStyle,
} from "lightweight-charts"

import type { Chart, PlanLevel } from "@/api/types"

import type { ChartColors } from "./chartColors"

const PRICE_SHARE = 4
const VOLUME_SHARE = 1
// Keeps the newest bar off the price axis.
const SPACE_AFTER_LAST_BAR = 12
// The names of the plan's lines stand there, at the right end of the lines.
const SPACE_FOR_LINE_NAMES = 72

/** How the lines of the price levels look, in the order of the levels. */
export const LEVEL_STYLES = [
  { lineStyle: LineStyle.LargeDashed, dashes: "6 6" },
  { lineStyle: LineStyle.Dashed, dashes: "2 2" },
  { lineStyle: LineStyle.SparseDotted, dashes: "1 4" },
] as const

interface DrawChartOptions {
  chart: Chart
  /** The prices of a plan, drawn as lines with their names. */
  planLevels: PlanLevel[]
  colors: ChartColors
  /** Gets the position of the bar under the crosshair; null when it leaves the chart. */
  onHover: (index: number | null) => void
}

/** Fills the element with the chart and keeps to its size. `remove()` it at the end. */
export function drawChart(
  element: HTMLElement,
  { chart, planLevels, colors, onHover }: DrawChartOptions
): IChartApi {
  const { bars, averages, levels } = chart
  const api = createChart(element, {
    autoSize: true,
    layout: {
      background: { color: colors.background },
      textColor: colors.text,
      fontFamily: getComputedStyle(element).fontFamily,
      fontSize: 11,
      // The page has the link to TradingView that the licence asks for instead.
      attributionLogo: false,
      panes: { separatorColor: colors.grid, enableResize: false },
    },
    grid: {
      vertLines: { visible: false },
      horzLines: { color: colors.grid },
    },
    rightPriceScale: { borderVisible: false },
    timeScale: {
      borderColor: colors.grid,
      rightOffsetPixels:
        planLevels.length > 0 ? SPACE_FOR_LINE_NAMES : SPACE_AFTER_LAST_BAR,
    },
    crosshair: { mode: CrosshairMode.Magnet },
    // The range buttons choose what is shown; the wheel scrolls the panel.
    handleScroll: false,
    handleScale: false,
  })

  const candles = api.addSeries(CandlestickSeries, {
    upColor: colors.background,
    borderUpColor: colors.up,
    wickUpColor: colors.up,
    downColor: colors.down,
    borderDownColor: colors.down,
    wickDownColor: colors.down,
    priceLineVisible: false,
    // The library makes room for the bars only.
    autoscaleInfoProvider: (original: () => AutoscaleInfo | null) =>
      withRoomFor(planLevels, original()),
  })
  candles.setData(
    bars.map(({ date, open, high, low, close }) =>
      open === null || high === null || low === null
        ? { time: date }
        : { time: date, open, high, low, close }
    )
  )

  averages.forEach(({ values }, position) => {
    const line = api.addSeries(LineSeries, {
      color: colors.averages[position % colors.averages.length],
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    })
    line.setData(
      bars.map(({ date }, index) => {
        const value = values[index] ?? null
        return value === null ? { time: date } : { time: date, value }
      })
    )
  })

  // Without titles, which would cover the newest candles: the legend names the lines.
  Object.values(levels).forEach((price, position) => {
    if (price === null) return
    candles.createPriceLine({
      price,
      color: colors.level,
      lineWidth: 1,
      lineStyle: LEVEL_STYLES[position % LEVEL_STYLES.length]?.lineStyle,
      axisLabelVisible: true,
    })
  })

  planLevels.forEach(({ name, price }) => {
    candles.createPriceLine({
      price,
      title: name,
      color: colors.plan,
      lineWidth: 1,
      lineStyle: LineStyle.Solid,
      axisLabelVisible: true,
    })
  })

  const volume = api.addSeries(
    HistogramSeries,
    {
      color: colors.volume,
      priceFormat: { type: "volume" },
      priceLineVisible: false,
      lastValueVisible: false,
    },
    1
  )
  volume.setData(
    bars.map(({ date, volume: value }) =>
      value === null ? { time: date } : { time: date, value }
    )
  )
  const [pricePane, volumePane] = api.panes()
  pricePane?.setStretchFactor(PRICE_SHARE)
  volumePane?.setStretchFactor(VOLUME_SHARE)

  // Every series has all dates, so the logical position is that of the bar.
  api.subscribeCrosshairMove(({ time, logical }) => {
    onHover(time === undefined || logical === undefined ? null : logical)
  })
  api.timeScale().fitContent()
  return api
}

/** The range of prices in view, widened so that every level is inside it. */
function withRoomFor(
  levels: PlanLevel[],
  info: AutoscaleInfo | null
): AutoscaleInfo | null {
  if (!info?.priceRange) return info
  const prices = levels.map(({ price }) => price)
  const { minValue, maxValue } = info.priceRange
  return {
    ...info,
    priceRange: {
      minValue: Math.min(minValue, ...prices),
      maxValue: Math.max(maxValue, ...prices),
    },
  }
}
