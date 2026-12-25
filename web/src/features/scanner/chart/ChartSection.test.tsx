import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, expect, it, vi } from "vitest"

import type { Chart, PlanLevel } from "@/api/types"
import {
  type Answer,
  CHART,
  fakeApi,
  httpError,
  META,
  ok,
  renderWithApi,
} from "@/test/fakeApi"

import { ChartSection } from "./ChartSection"

type HoverHandler = (event: { time?: string; logical?: number }) => void

/** What the page asked the chart library to draw, for the newest chart. */
const drawn = vi.hoisted(() => ({
  series: [] as {
    type: string
    options: object
    data: unknown[]
    levels: unknown[]
  }[],
  options: {},
  hover: undefined as HoverHandler | undefined,
  removed: 0,
}))

vi.mock("lightweight-charts", () => ({
  CandlestickSeries: "candles",
  HistogramSeries: "histogram",
  LineSeries: "line",
  LineStyle: { Solid: 0, Dashed: 2, LargeDashed: 3, SparseDotted: 4 },
  CrosshairMode: { Magnet: 1 },
  createChart: (_element: unknown, options: object) => {
    drawn.options = options
    drawn.series = []
    return {
      addSeries: (type: string, seriesOptions: object) => {
        const series = {
          type,
          options: seriesOptions,
          data: [] as unknown[],
          levels: [] as unknown[],
          setData: (data: unknown[]) => (series.data = data),
          createPriceLine: (line: unknown) => series.levels.push(line),
        }
        drawn.series.push(series)
        return series
      },
      panes: () => [],
      timeScale: () => ({ fitContent: vi.fn() }),
      subscribeCrosshairMove: (handler: HoverHandler) => {
        drawn.hover = handler
      },
      remove: () => (drawn.removed += 1),
    }
  },
}))

const CHART_AAA = "GET /api/stocks/AAA/chart"
const readout = () => screen.findByRole("group", { name: "Values of a bar" })

beforeEach(() => {
  drawn.removed = 0
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
})

function show(answer: Answer | (() => Answer | Promise<Answer>)) {
  const fetchMock = fakeApi({ [CHART_AAA]: answer })
  renderWithApi(<ChartSection ticker="AAA" meta={META} />)
  return fetchMock
}

it("draws the bars, averages, volume and levels of the API", async () => {
  show(ok(CHART))
  await readout()
  const [candles, short, medium, volume] = drawn.series
  expect(drawn.series.map(({ type }) => type)).toEqual([
    "candles",
    "line",
    "line",
    "histogram",
  ])
  expect(candles?.data).toEqual([
    { time: "2026-12-17", open: 10, high: 12, low: 9, close: 11 },
    { time: "2026-12-18", open: 11, high: 13, low: 10, close: 12 },
    { time: "2026-12-21" },
  ])
  expect(short?.data).toEqual([
    { time: "2026-12-17", value: 10.1 },
    { time: "2026-12-18", value: 10.2 },
    { time: "2026-12-21", value: 10.3 },
  ])
  expect(medium?.data).toEqual([
    { time: "2026-12-17" },
    { time: "2026-12-18", value: 9.5 },
    { time: "2026-12-21" },
  ])
  expect(volume?.data[1]).toEqual({ time: "2026-12-18", value: 2_000_000 })
  expect(candles?.levels).toMatchObject([
    { price: 9.25, lineStyle: 3 },
    { price: 13.5, lineStyle: 2 },
  ])
  // Named beside the chart: a title would cover the newest candles.
  for (const level of candles?.levels ?? []) {
    expect(level).not.toHaveProperty("title")
  }
  expect(screen.getByRole("group", { name: "Price levels" })).toHaveTextContent(
    /^Swing low9.25Swing high13.50$/
  )
  expect(screen.getByText(/^Daily bars/)).toHaveTextContent(
    "adjusted for splits and dividends"
  )
  expect(drawn.options).toMatchObject({ layout: { attributionLogo: false } })
  expect(screen.getByRole("link", { name: /TradingView/ })).toHaveAttribute(
    "href",
    "https://www.tradingview.com/"
  )
})

const PLAN = [
  { id: "stop", name: "Stop-loss", price: 8, change: -0.36, rule: "" },
  { id: "target", name: "Sell level", price: 14.9, change: 0.19, rule: "" },
] satisfies PlanLevel[]

it("draws the levels of a plan with their names, and makes room for them", async () => {
  fakeApi({ [CHART_AAA]: ok(CHART) })
  renderWithApi(<ChartSection ticker="AAA" meta={META} planLevels={PLAN} />)
  await readout()
  const [candles] = drawn.series
  // The levels that the chart always has stay.
  expect(candles?.levels).toMatchObject([
    { price: 9.25 },
    { price: 13.5 },
    { price: 8, title: "Stop-loss", lineStyle: 0 },
    { price: 14.9, title: "Sell level", lineStyle: 0 },
  ])
  expect(screen.getByRole("group", { name: "Price levels" })).toHaveTextContent(
    "Swing low9.25Swing high13.50Stop-loss8.00Sell level14.90"
  )
  const { autoscaleInfoProvider: scale } = candles?.options as {
    autoscaleInfoProvider: (original: () => unknown) => unknown
  }
  expect(scale(() => ({ priceRange: { minValue: 9, maxValue: 13 } }))).toEqual({
    priceRange: { minValue: 8, maxValue: 14.9 },
  })
  expect(scale(() => ({ priceRange: { minValue: 5, maxValue: 20 } }))).toEqual({
    priceRange: { minValue: 5, maxValue: 20 },
  })
  expect(scale(() => null)).toBeNull()
})

it("shows the last bar, or the one under the crosshair", async () => {
  show(ok(CHART))
  expect(await readout()).toHaveTextContent(
    "Mon, 21 Dec 2026Open–High–Low0.00Close12.50Volume–20-day average10.3050-day average–"
  )
  act(() => drawn.hover?.({ time: "2026-12-18", logical: 1 }))
  expect(await readout()).toHaveTextContent(
    "Fri, 18 Dec 2026Open11.00High13.00Low10.00Close12.00Volume2M20-day average10.2050-day average9.50"
  )
  act(() => drawn.hover?.({}))
  expect(await readout()).toHaveTextContent("Mon, 21 Dec 2026")
})

it("asks for another range and keeps the old chart until it is there", async () => {
  const weekly: Chart = { ...CHART, range: "5y", interval: "week" }
  let answerWeekly: (answer: Answer) => void = () => undefined
  let calls = 0
  const fetchMock = show(() => {
    calls += 1
    if (calls === 1) return ok(CHART)
    return new Promise<Answer>((resolve) => (answerWeekly = resolve))
  })
  await readout()
  const ranges = within(screen.getByRole("radiogroup", { name: "Range" }))
  expect(ranges.getByRole("radio", { name: "1 year" })).toBeChecked()
  await userEvent.click(ranges.getByRole("radio", { name: "5 years" }))
  await waitFor(() => {
    expect(
      fetchMock.mock.calls.map(([request]) => new URL(request.url).search)
    ).toEqual(["?range=1y", "?range=5y"])
  })
  expect(screen.getByText(/^Daily bars/)).toBeVisible()
  answerWeekly(ok(weekly))
  expect(await screen.findByText(/^Weekly bars/)).toBeVisible()
  expect(await readout()).toHaveTextContent("Week to Mon, 21 Dec 2026")
  expect(drawn.removed).toBe(1)
})

it("says that the chart is loading", () => {
  show(() => new Promise<Answer>(() => undefined))
  expect(screen.getByRole("status")).toHaveTextContent("Loading the chart")
})

it("offers to try again after an error", async () => {
  let fails = true
  show(() => (fails ? httpError(500, "The disk is full.") : ok(CHART)))
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The chart could not be loaded. The disk is full."
  )
  fails = false
  await userEvent.click(screen.getByRole("button", { name: "Try again" }))
  await readout()
})

it.each([
  httpError(404, "No prices are cached for AAA."),
  ok({ ...CHART, bars: [], averages: [] }),
])("says when a stock has no prices", async (answer) => {
  show(answer)
  expect(
    await screen.findByText("There are no prices to draw for AAA.")
  ).toBeVisible()
})
