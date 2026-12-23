/** A stand-in for the API, and helpers to show parts of the app on top of it. */

import { QueryClientProvider } from "@tanstack/react-query"
import { render } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { vi } from "vitest"

import { createQueryClient } from "@/api/queries"
import type { Meta, Scan, ScanStatus } from "@/api/types"
import { AppRoutes } from "@/app/AppRoutes"

export const META: Meta = {
  disclaimer: "This is a research aid, not financial advice.",
  variants: [
    { id: "all_groups", name: "All groups", description: "The average." },
    { id: "best_entry", name: "Best entry", description: "The best." },
  ],
  default_variant: "all_groups",
  signal_groups: [{ id: "trend", name: "Trend" }],
  entry_score: { id: "entry", name: "Entry", groups: ["breakout"] },
  signals: [
    { id: "T1", group: "trend", name: "Uptrend", description: "Going up." },
  ],
  details: [{ id: "sma20", name: "20-day average", kind: "price" }],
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
  chart_ranges: [{ id: "3m", name: "3 months" }],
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
  rows: [],
  excluded: [],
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
 * a working API with one stored scan. Returns the mocked `fetch`.
 */
export function fakeApi(endpoints: Record<string, Endpoint> = {}) {
  const all: Record<string, Endpoint> = {
    "GET /api/meta": ok(META),
    "GET /api/scan/latest": ok(SCAN),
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

export function renderApp(path = "/") {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>
  )
}
