/** A stand-in for the API, and helpers to show parts of the app on top of it. */

import { QueryClientProvider } from "@tanstack/react-query"
import { render } from "@testing-library/react"
import type { ReactNode } from "react"
import { MemoryRouter } from "react-router"
import { vi } from "vitest"

import { createQueryClient } from "@/api/queries"
import type {
  Bar,
  Chart,
  CompanyStatus,
  Meta,
  News,
  Rating,
  Scan,
  ScanStatus,
} from "@/api/types"
import { AppRoutes } from "@/app/AppRoutes"

import { BACKTEST } from "./fakeBacktest"
import { fakeOutlooks, NOTHING_SCORED } from "./fakeTrackRecord"

export const META: Meta = {
  disclaimer: "This is a research aid, not financial advice.",
  variants: [
    { id: "all_groups", name: "All groups", description: "The average." },
    { id: "best_entry", name: "Best entry", description: "The best." },
  ],
  default_variant: "all_groups",
  list_ratings: [
    {
      id: "chance",
      name: "Chance of gain",
      description: "How likely the price is higher at the end.",
    },
    {
      id: "best_entry",
      name: "Good signs",
      description: "How many good signs there are.",
    },
    {
      id: "all_groups",
      name: "All groups",
      description: "Rewards broad agreement.",
    },
  ],
  default_order: "chance",
  chance: {
    name: "Chance of gain",
    description: "How likely the price is higher at the end.",
    span: {
      name: "Time span",
      description: "Where the chance stands out most.",
    },
    no_span: { name: "None", description: "The chance does not stand out." },
    base: {
      name: "Normal chance",
      description: "How often any stock closed higher.",
    },
    edge: "Above normal",
    contributions: {
      name: "What moves the chance",
      description: "Points of each value.",
    },
    confirmed: "Confirmed",
    not_confirmed: "Not confirmed",
    spans: [
      {
        id: "medium",
        name: "Medium",
        description: "About a month.",
        horizon: 20,
      },
    ],
    features: [
      {
        id: "rsi",
        name: "RSI",
        description: "Recent movement.",
        unit: "number",
      },
    ],
    notes: ["The chance is a statistic of the past."],
  },
  buy_rating: {
    name: "Buy rating",
    description: "Timing and quality.",
    timing_weight: 0.6,
    quality_weight: 0.4,
    change: "Against the earlier day.",
    timing_only: { name: "Timing only", description: "The timing alone." },
    all_timing_only: "No stock has company figures.",
    check_scope: "Only the timing part is tested.",
  },
  quality: { name: "Quality", description: "Relative to the others." },
  company_figures: [
    {
      id: "revenue_growth",
      name: "Revenue growth",
      description: "More sales.",
      unit: "percent",
      higher_is_better: true,
      scope: "preset",
    },
    {
      id: "free_cash_flow",
      name: "Cash flow sign",
      description: "Cash.",
      unit: "sign",
      higher_is_better: true,
      scope: "sector",
    },
    {
      id: "debt",
      name: "Debt level",
      description: "Debt.",
      unit: "share",
      higher_is_better: false,
      scope: "sector",
    },
    {
      id: "pe",
      name: "Price to earnings",
      description: "The price.",
      unit: "multiple",
      higher_is_better: false,
      scope: "sector",
    },
  ],
  figure_scopes: [
    { id: "preset", name: "Whole preset" },
    { id: "sector", name: "Sector" },
  ],
  earnings_flag: {
    id: "EARN",
    name: "Earnings report soon",
    description: "It changes no rating.",
  },
  invalidation: {
    name: "Invalidation level",
    description: "The nearest support.",
    none: "There is no level.",
  },
  company: "Company",
  explanation: {
    name: "Explanation",
    sample_notice: "Only a sample.",
    flag: { id: "AI", name: "Explained", description: "By the model." },
    sample_flag: {
      id: "SAMPLE",
      name: "Sample explanation",
      description: "By code.",
    },
    why: "Why this rating",
    outlook: "Outlook",
    risks: "Risks",
    company_quality: "Company quality",
    what_to_expect: "What to expect",
    base_rate: { name: "Base rate", description: "How it is measured." },
    news_adjustment: {
      name: "News adjustment",
      description: "At most 15 points.",
    },
    no_adjustment: "The news changes nothing.",
  },
  check: {
    name: "Stock check",
    what_happened: "What happened",
    price_reaction: "How the price reacted",
    what_to_watch: "What to watch",
    prices: "Prices and signals",
    market: "Market conditions",
    statistics: "Statistics of past cases",
    news_count: "News",
    first_day: "News session",
    stock: "Stock",
    difference: "Difference",
    quote_note: "It can be delayed.",
    no_news: "There is no news.",
    notes: ["They only coincided."],
  },
  news: "News is for the top stocks only.",
  news_shown: 10,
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
  timing_only_count: 1320,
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

/** A timing-only rating without group contributions; tests add what they are about. */
export function rating(rank: number, buy: number, change: number | null = 0) {
  return {
    rank,
    timing: buy,
    buy,
    color: `rgb(${rank}, 200, 90)`,
    timing_only: true as boolean,
    timing_change: change,
    buy_change: change,
    contributions: null,
    entry_group: null,
    timing_points: buy,
    quality_points: null as number | null,
  } satisfies Rating
}

export const IDLE: ScanStatus = {
  state: "idle",
  phase: null,
  phase_name: null,
  done: null,
  total: null,
  run_id: null,
  scan_date: null,
  backtest_run_id: null,
  warning: null,
  notices: [],
  explanations: null,
  error: null,
  started_at: null,
  finished_at: null,
}

export const COMPANY_STATUS: CompanyStatus = {
  members: 1502,
  with_figures: 1502,
  due: 0,
  oldest: "2026-12-20T14:44:00Z",
  newest: "2026-12-23T14:44:00Z",
  key_configured: true,
  notice: null,
}

/** Stored news of a stock: `count` items of `total`, the newest first. */
export function fakeNews(ticker: string, count: number, total = count): News {
  const items = Array.from({ length: count }, (_, index) => ({
    headline: `Headline ${index + 1}`,
    source: "Wire",
    published_at: "2026-12-22T14:44:00Z",
    link: `https://news.example/${index + 1}`,
    summary: `Summary ${index + 1}`,
  }))
  return { ticker, total, items }
}

export type Answer = { status: number; body: unknown }
type Endpoint = Answer | ((request: Request) => Answer | Promise<Answer>)

export function ok(body: unknown): Answer {
  return { status: 200, body }
}

export function httpError(status: number, detail: string): Answer {
  return { status, body: { detail } }
}

/**
 * Replaces the network. Endpoints are named "GET /api/meta"; the given ones are added to
 * a working API with one stored scan and backtest, and without scored outlooks. Returns the mocked `fetch`.
 */
export function fakeApi(endpoints: Record<string, Endpoint> = {}) {
  const all: Record<string, Endpoint> = {
    "GET /api/meta": ok(META),
    "GET /api/scan/latest": ok(SCAN),
    "GET /api/backtest/latest": ok(BACKTEST),
    "GET /api/scan/status": ok(IDLE),
    "GET /api/track-record": ok(NOTHING_SCORED),
    "GET /api/history/outlooks": ok(fakeOutlooks([])),
    "GET /api/company/status": ok(COMPANY_STATUS),
    ...endpoints,
  }
  const fetchMock = vi.fn(async (request: Request) => {
    const name = `${request.method} ${new URL(request.url).pathname}`
    const endpoint = all[name]
    if (!endpoint) throw new Error(`no fake for ${name}`)
    const { status, body } =
      typeof endpoint === "function" ? await endpoint(request) : endpoint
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
