/** A stand-in for the API, and helpers to show parts of the app on top of it. */

import { QueryClientProvider } from "@tanstack/react-query"
import { render } from "@testing-library/react"
import type { ReactNode } from "react"
import { MemoryRouter } from "react-router"
import { vi } from "vitest"

import { createQueryClient } from "@/api/queries"
import type { Bar, Chart, Meta, Rating, Scan, ScanStatus } from "@/api/types"
import { AppRoutes } from "@/app/AppRoutes"

import { BACKTEST } from "./fakeBacktest"

export const META: Meta = {
  disclaimer: "This is a research aid, not financial advice.",
  variants: [
    { id: "all_groups", name: "All groups", description: "The average." },
    { id: "best_entry", name: "Best entry", description: "The best." },
  ],
  default_variant: "all_groups",
  signal_groups: [
    { id: "trend", name: "Trend" },
    { id: "breakout", name: "Breakout" },
    { id: "pullback", name: "Pullback" },
    { id: "momentum", name: "Momentum" },
    { id: "volume", name: "Volume" },
    { id: "relative_strength", name: "Relative strength" },
  ],
  entry_score: {
    id: "entry",
    name: "Entry",
    groups: ["breakout", "pullback", "momentum"],
  },
  signals: [
    { id: "T1", group: "trend", name: "Uptrend", description: "Going up." },
    { id: "T2", group: "trend", name: "Cross", description: "Crossed." },
    { id: "P1", group: "pullback", name: "Dip", description: "Dipped." },
    { id: "V1", group: "volume", name: "Heavy", description: "Much traded." },
  ],
  details: [
    { id: "sma20", name: "20-day average", kind: "price" },
    { id: "obv", name: "On-balance volume", kind: "number" },
    { id: "swing_low", name: "Swing low", kind: "price" },
    { id: "swing_high", name: "Swing high", kind: "price" },
    { id: "breakout_level", name: "Breakout level", kind: "price" },
    { id: "m3_above_zero", name: "Cross above zero", kind: "flag" },
  ],
  exclusion_reasons: [
    { id: "no_data", name: "No price data" },
    { id: "price", name: "Price too low" },
  ],
  market_components: [
    { id: "index_trend", name: "Index trend" },
    { id: "breadth", name: "Breadth" },
  ],
  market_figures: [
    { id: "percent_above_sma50", name: "Above average", kind: "percent" },
    { id: "vix", name: "VIX", kind: "level" },
    { id: "index_above_sma50", name: "Index above average", kind: "flag" },
  ],
  chart_ranges: [
    { id: "3m", name: "3 months" },
    { id: "1y", name: "1 year" },
    { id: "5y", name: "5 years" },
  ],
}

export const SCAN: Scan = {
  scan_date: "2026-12-21",
  created_at: "2026-12-23T14:44:00Z",
  preset: "sp1500",
  counts: {
    members: 1502,
    rated: 1320,
    excluded: 182,
    excluded_by_reason: { no_data: 0, price: 20 },
  },
  change_sessions: 5,
  timing_only: true,
  market: {
    score: 55.5,
    color: "hsl(67, 70%, 58%)",
    components: { index_trend: 33.3, breadth: null },
    figures: { percent_above_sma50: 42.6, vix: 15.3, index_above_sma50: false },
    mkt: true,
    text: "43% of stocks above their 50-day average",
  },
  market_regime: "market_high",
  rows: [],
  excluded: [],
}

/** A chart of three bars: the last has no 50-day average and no opening prices. */
export const CHART: Chart = {
  ticker: "AAA",
  range: "1y",
  interval: "day",
  bars: [
    bar("2026-12-17", 10, 12, 9, 11, 1_500_000),
    bar("2026-12-18", 11, 13, 10, 12, 2_000_000),
    { ...bar("2026-12-21", 0, 0, 0, 12.5, null), open: null, high: null },
  ],
  averages: [
    { name: "20-day average", values: [10.1, 10.2, 10.3] },
    { name: "50-day average", values: [null, 9.5, null] },
  ],
  levels: { swing_low: 9.25, swing_high: 13.5, breakout_level: null },
}

function bar(
  date: string,
  open: number,
  high: number,
  low: number,
  close: number,
  volume: number | null
): Bar {
  return { date, open, high, low, close, volume }
}

/** A rating without parts; tests add what they are about. */
export function rating(rank: number, buy: number, change: number | null = 0) {
  return {
    rank,
    timing: buy,
    buy,
    color: `rgb(${rank}, 200, 90)`,
    timing_only: true,
    timing_change: change,
    buy_change: change,
    contributions: null,
    entry_group: null,
  } satisfies Rating
}

export const IDLE: ScanStatus = {
  state: "idle",
  phase: null,
  done: null,
  total: null,
  run_id: null,
  scan_date: null,
  warning: null,
  error: null,
  started_at: null,
  finished_at: null,
}

export type Answer = { status: number; body: unknown }
type Endpoint = Answer | (() => Answer | Promise<Answer>)

export function ok(body: unknown): Answer {
  return { status: 200, body }
}

export function httpError(status: number, detail: string): Answer {
  return { status, body: { detail } }
}

/**
 * Replaces the network. Endpoints are named "GET /api/meta"; the given ones are added to
 * a working API with one stored scan and backtest. Returns the mocked `fetch`.
 */
export function fakeApi(endpoints: Record<string, Endpoint> = {}) {
  const all: Record<string, Endpoint> = {
    "GET /api/meta": ok(META),
    "GET /api/scan/latest": ok(SCAN),
    "GET /api/backtest/latest": ok(BACKTEST),
    "GET /api/scan/status": ok(IDLE),
    ...endpoints,
  }
  const fetchMock = vi.fn(async (request: Request) => {
    const name = `${request.method} ${new URL(request.url).pathname}`
    const endpoint = all[name]
    if (!endpoint) throw new Error(`no fake for ${name}`)
    const { status, body } =
      typeof endpoint === "function" ? await endpoint() : endpoint
    return Response.json(body, { status })
  })
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

/** Replaces the network with one where nothing answers. */
export function apiDown() {
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")))
}

/** Renders something that uses the API. */
export function renderWithApi(children: ReactNode, path = "/") {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>{children}</MemoryRouter>
    </QueryClientProvider>
  )
}

/** Renders the whole app at an address, and optionally something beside it. */
export function renderApp(path = "/", beside?: ReactNode) {
  return renderWithApi(
    <>
      <AppRoutes />
      {beside}
    </>,
    path
  )
}
