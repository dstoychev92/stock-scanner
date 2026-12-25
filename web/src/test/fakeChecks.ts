/** Checks on demand for the tests: one by the AI model, and what differs in the other states. */

import type { Check, Reaction, StoredCheck } from "@/api/types"

import { BY_THE_MODEL } from "./fakeExplanations"

const DAYS = { start: "2026-12-17", end: "2026-12-18" }

/** Two sessions with news: of the newer one no move is known, of the older one all are. */
const REACTIONS: Reaction[] = [
  {
    session: "2026-12-21",
    news_count: 1,
    first_day: {
      ...DAYS,
      stock: 0.0125,
      benchmark: null,
      difference: null,
      missing: "no prices of SPY",
    },
    following: {
      ...DAYS,
      stock: null,
      benchmark: null,
      difference: null,
      missing: "not known yet",
    },
    volume_ratio: null,
    volume_missing: "too few days",
  },
  {
    session: "2026-12-18",
    news_count: 5,
    first_day: {
      ...DAYS,
      stock: 0.0275,
      benchmark: 0.0148,
      difference: 0.0127,
      missing: null,
    },
    following: {
      ...DAYS,
      stock: -0.0138,
      benchmark: 0.0097,
      difference: -0.0235,
      missing: null,
    },
    volume_ratio: 3.314,
    volume_missing: null,
  },
]

/** Written by the AI model just now, with news and all ratings. */
export const CHECK: Check = {
  ticker: "AAA",
  name: "Alpha Works",
  sector: "Energy",
  state: "written",
  message: null,
  origin: "new",
  origin_text: "This is a new check.",
  checked_at: "2026-12-22T14:44:00Z",
  as_of: "2026-12-21",
  close: 1234.5,
  market_date: "2026-12-18",
  backtest_date: "2026-12-17",
  news_text: "The news was downloaded for this check.",
  latest_price: { price: 1250, time: "2026-12-22T14:40:00Z", change: 0.0126 },
  notices: ["The earnings date could not be downloaded."],
  news: [
    {
      id: "n1",
      published_at: "2026-12-21T14:44:00Z",
      session: "2026-12-21",
      headline: "Alpha opens a plant",
      source: "Wire",
      link: "https://news.example/plant",
    },
    {
      id: "n2",
      published_at: "2026-12-18T14:44:00Z",
      session: "2026-12-18",
      headline: "Alpha wins an order",
      source: "Paper",
      link: null,
    },
  ],
  news_left_out: "4 older items are left out.",
  benchmark: "SPY",
  following_name: "Next 3 sessions",
  volume_name: "Volume / 20-day mean",
  reactions: REACTIONS,
  rated: {
    best_strategy: "long_term",
    ratings: [
      {
        id: "short_term",
        name: "Short-term",
        signs: 50,
        rating: 50,
        color: "rgb(4, 200, 90)",
        signs_only: false,
      },
      {
        id: "medium_term",
        name: "Medium-term",
        signs: 50.1,
        rating: 65.6,
        color: "rgb(2, 200, 90)",
        signs_only: false,
      },
      {
        id: "long_term",
        name: "Long-term",
        signs: 60.2,
        rating: 71.4,
        color: "rgb(1, 200, 90)",
        signs_only: false,
      },
    ],
    chance: null,
    signals: ["T1", "P1"],
    warnings: ["W1"],
    invalidation: { price: 1201.456, name: "20-day average" },
    quality: {
      rating: 88.2,
      color: "rgb(3, 200, 90)",
      fetched_at: "2026-12-20T14:44:00Z",
    },
    no_quality_reason: null,
    earnings: { date: "2026-12-24", sessions: 3, soon: true },
  },
  not_rated: [],
  written: {
    created_at: "2026-12-22T14:44:00Z",
    explanation: BY_THE_MODEL,
    what_happened: [
      {
        title: "A new plant",
        text: "The company opened a plant.",
        sources: [
          {
            headline: "Alpha opens a plant",
            source: "Wire",
            date: "2026-12-21",
            link: "https://news.example/plant",
          },
        ],
      },
    ],
    price_reaction: [
      { text: "The stock rose by 2.75%.", sessions: ["2026-12-18"] },
      {
        text: "Both days were stronger than the index.",
        sessions: ["2026-12-21", "2026-12-18"],
      },
      { text: "The newest day is open.", sessions: ["2026-12-21"] },
    ],
    what_to_watch: ["The earnings report.", "The next order."],
  },
}

/** The same check as the page finds it later. */
export const CACHED: Check = {
  ...CHECK,
  origin: "cached",
  origin_text: "This is a stored check.",
}

export const UNRATED: Check = {
  ...CHECK,
  state: "unrated",
  message: "This stock has no rating, so nothing was written.",
  rated: null,
  not_rated: ["Price too low"],
  written: null,
}

export function stored(check: Check): StoredCheck {
  return { ticker: check.ticker, check, empty: null }
}

export function neverChecked(ticker: string): StoredCheck {
  return { ticker, check: null, empty: `${ticker} was not checked yet.` }
}
