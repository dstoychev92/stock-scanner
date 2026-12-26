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
  SignalInfo,
} from "@/api/types"
import { AppRoutes } from "@/app/AppRoutes"

import { ALERT_LEVELS, NO_ALERTS, NO_LOG, NONE_UNSEEN } from "./fakeAlerts"
import { BACKTEST } from "./fakeBacktest"
import { CHANCE_META, CHANCE_MODEL } from "./fakeChance"
import { NO_REVIEW } from "./fakeLearning"
import { PLAN_TESTS, PLANS_META } from "./fakePlans"
import { EMPTY_PORTFOLIO } from "./fakePortfolio"
import { fakeOutlooks, NOTHING_SCORED } from "./fakeTrackRecord"

function component(id: string, name: string, signals: string[]) {
  return {
    id,
    name,
    description: `About ${name}.`,
    weight: 0.5,
    mode: "any" as const,
    signals,
  }
}

/** A good sign, or a warning if it belongs to no group. */
function sign(
  id: string,
  group: SignalInfo["group"],
  name: string,
  description: string
): SignalInfo {
  const kind = group === null ? "warning" : "good"
  return { id, kind, group, name, description }
}

export const META: Meta = {
  disclaimer: "This is a research aid, not financial advice.",
  strategies: [
    {
      id: "short_term",
      name: "Short-term",
      description: "A quick move.",
      holding_time: "days",
      quality_weight: 0,
      check_horizons: [5],
      components: [
        component("trigger", "Entry trigger", ["P1"]),
        component("trend", "Uptrend behind it", ["T1"]),
      ],
    },
    {
      id: "medium_term",
      name: "Medium-term",
      description: "A trend.",
      holding_time: "weeks",
      quality_weight: 0.4,
      check_horizons: [20],
      components: [
        component("trend", "Uptrend", ["T1", "T2"]),
        component("entry", "Entry", ["P1"]),
      ],
    },
    {
      id: "long_term",
      name: "Long-term",
      description: "A sound company.",
      holding_time: "months",
      quality_weight: 0.4,
      check_horizons: [20, 60],
      components: [
        component("long_trend", "Long trend", ["T1"]),
        component("accumulation", "Accumulation", ["V1"]),
      ],
    },
  ],
  best_strategy: {
    name: "Strategy",
    description: "The highest rating.",
    none: "No strategy fits",
  },
  orders: [
    { id: "best", name: "Best strategy", description: "The best first." },
    { id: "short_term", name: "Short-term", description: "By this one." },
    { id: "medium_term", name: "Medium-term", description: "By this one." },
    { id: "long_term", name: "Long-term", description: "By this one." },
  ],
  default_order: "best",
  chance: {
    name: "Chance of gain",
    description: "A statistic kept as evidence, not a rating.",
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
    ...CHANCE_META,
    figures: [
      { id: "cases", name: "Cases", description: "Days with an outcome." },
      { id: "gain_share", name: "Gains", description: "Closed higher." },
      { id: "brier", name: "Error, chances", description: "Lower is better." },
      {
        id: "reference_brier",
        name: "Error, normal chance",
        description: "Always the same chance.",
      },
      { id: "skill", name: "Skill", description: "Below zero is worse." },
      {
        id: "within_day_auc",
        name: "Ranked right in a day",
        description: "Lots give 50%.",
      },
      { id: "top_share", name: "Gains, highest 10%", description: "The top." },
      {
        id: "bottom_share",
        name: "Gains, lowest 10%",
        description: "The bottom.",
      },
    ],
    too_few_cases: { name: "too few cases", description: "Fewer than 30." },
    notes: ["The chance is a statistic of the past."],
  },
  plans: PLANS_META,
  portfolio: {
    record_note: "It only records and places no orders.",
    strategy_note: "Its levels are followed from the price paid.",
    edit_note: "The stock, the kind and the strategy stay.",
    delete_note: "This cannot be undone.",
  },
  alert_levels: ALERT_LEVELS,
  rating: {
    description: "A checklist of good signs.",
    parts: "Signs and quality.",
    signs: "Signs",
    change: "Against the earlier day.",
    signs_only: { name: "Signs only", description: "The signs alone." },
    all_signs_only: "No stock has company figures.",
    check_scope: "Only the signs are tested.",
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
  held: {
    held: { id: "HELD", name: "Held", description: "You hold it." },
    outside_list: {
      id: "NOT IN LIST",
      name: "Not in the scanned list",
      description: "It has no rank.",
    },
    fails_filters: {
      id: "FILTERED",
      name: "Fails the filters",
      description: "It has no rank.",
    },
    no_rank: "Held stocks without a rank",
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
  signals: [
    sign("T1", "trend", "Uptrend", "Going up."),
    sign("T2", "trend", "Cross", "Crossed."),
    sign("P1", "pullback", "Dip", "Dipped."),
    sign("V1", "volume", "Heavy", "Much traded."),
    sign("W1", null, "Downtrend", "Going down."),
    sign("W2", null, "Breakdown", "Broke down."),
  ],
  sign_kinds: [
    { id: "good", name: "Good signs", description: "They make the ratings." },
    { id: "warning", name: "Warning signs", description: "Only shown." },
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
  min_rating: 60,
  signs_only: true,
  signs_only_count: 1320,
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

/** A rating of signs only, without components; tests add what they are about. */
export function rating(rank: number, value: number, change: number | null = 0) {
  return {
    rank,
    position: rank,
    rating: value,
    signs: value,
    color: `rgb(${rank}, 200, 90)`,
    signs_only: true as boolean,
    signs_change: change,
    rating_change: change,
    components: {},
    quality_points: 0,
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
 * a working API with one stored scan and backtest, without scored outlooks and with an empty
 * portfolio, so without alerts, and before the first review. Returns the mocked `fetch`.
 */
export function fakeApi(endpoints: Record<string, Endpoint> = {}) {
  const all: Record<string, Endpoint> = {
    "GET /api/meta": ok(META),
    "GET /api/scan/latest": ok(SCAN),
    "GET /api/backtest/latest": ok(BACKTEST),
    "GET /api/scan/status": ok(IDLE),
    "GET /api/chance": ok(CHANCE_MODEL),
    "GET /api/plans": ok(PLAN_TESTS),
    "GET /api/track-record": ok(NOTHING_SCORED),
    "GET /api/history/outlooks": ok(fakeOutlooks([])),
    "GET /api/company/status": ok(COMPANY_STATUS),
    "GET /api/portfolio": ok(EMPTY_PORTFOLIO),
    "GET /api/alerts": ok(NO_ALERTS),
    "GET /api/alerts/count": ok(NONE_UNSEEN),
    "GET /api/alerts/log": ok(NO_LOG),
    "GET /api/learning": ok(NO_REVIEW),
    "GET /api/learning/count": ok({ waiting: 0 }),
    ...endpoints,
  }
  const fetchMock = vi.fn(async (request: Request) => {
    const name = `${request.method} ${new URL(request.url).pathname}`
    const endpoint = all[name]
    if (!endpoint) throw new Error(`no fake for ${name}`)
    const { status, body } =
      typeof endpoint === "function" ? await endpoint(request) : endpoint
    // An answer without a body must not have one, not even null.
    return status === 204
      ? new Response(null, { status })
      : Response.json(body, { status })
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
