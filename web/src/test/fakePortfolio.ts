/** Positions with invented numbers, one for each thing that the screens of the portfolio show. */

import type {
  BrokenHistory,
  Portfolio,
  PortfolioPrefill,
  Position,
  PositionDetails,
  Purchase,
  PurchaseSnapshot,
  Split,
  Transaction,
} from "@/api/types"

import { FROM_A_RUN } from "./fakeTrackRecord"

const NOTES = ["The app only records.", "Dividends are not counted."]

/** What the app showed about a rated stock on the day of its purchase. */
export const SNAPSHOT: PurchaseSnapshot = {
  taken_at: "2026-12-01T10:00:00Z",
  state: "rated",
  message: null,
  scan_date: "2026-12-01",
  date_note: null,
  close: 100,
  ratings: [
    {
      strategy: "short_term",
      base: 70,
      adjustment: 5,
      final: 75,
      color: "rgb(1, 2, 3)",
    },
    {
      strategy: "medium_term",
      base: 40,
      adjustment: null,
      final: 40,
      color: "rgb(4, 5, 6)",
    },
    {
      strategy: "long_term",
      base: 20,
      adjustment: null,
      final: 20,
      color: "rgb(7, 8, 9)",
    },
  ],
  best_strategy: "short_term",
  signals: ["T1"],
  warnings: [],
  quality: 61.2,
  invalidation: { price: 91.5, name: "Swing low" },
  market_score: 48,
  market_text: "Calm market",
  outlook: {
    direction: "above",
    probability_percent: 55,
    horizon_sessions: 20,
    text: "55% chance of a higher close",
    base_rate: "52% of the similar cases",
    is_sample: true,
    source: FROM_A_RUN,
    as_of: "2026-12-01",
    written_at: "2026-12-01T09:00:00Z",
  },
  strategy: "short_term",
  plan: null,
}

/** A purchase for the short term whose stop-loss was reached. */
const STOPPED: Purchase = {
  transaction_id: 11,
  date: "2026-12-01",
  snapshot: SNAPSHOT,
  plan: {
    strategy: "short_term",
    name: "Short-term plan",
    day: "2026-12-01",
    problem: null,
    session: 9,
    until: "2026-12-21",
    stop: 95,
    stop_reached_on: "2026-12-08",
    target: 115,
    target_reached_on: null,
    max_sessions: 10,
    time_limit_on: null,
    exit_level: null,
    closed_below_on: null,
    ended_by: "stop",
    ended_on: "2026-12-08",
    sentences: ["The stop-loss was reached on 2026-12-08."],
  },
  invalidation: {
    price: 91.5,
    name: "Swing low",
    since: "2026-12-01",
    closes: 14,
    closed_below_on: "2026-12-10",
    sentence: "The first close below 91.50 was on 2026-12-10.",
  },
}

/** An open position in a stock of the scan, with a named strategy. */
export const HELD: Position = {
  id: 11,
  ticker: "AAA",
  name: "Alpha Works",
  is_open: true,
  opened_on: "2026-12-01",
  changed_on: "2026-12-01",
  closed_on: null,
  days_held: 20,
  shares: 12.5,
  average_cost: 100,
  cost_basis: 1250,
  valuation: {
    price: 90,
    price_date: "2026-12-21",
    value: 1125,
    unrealised: -125,
    unrealised_return: -0.1,
  },
  total_cost: 1250,
  total_proceeds: 0,
  realised: 0,
  realised_return: null,
  index: {
    figures: {
      paid_in: 1250,
      paid_out: 0,
      value: 1275,
      result: 25,
      result_return: 0.02,
    },
    plain_return: 0.02,
    until: "2026-12-21",
    difference: -150,
    problem: null,
  },
  purchases: [STOPPED],
  ratings_now: {
    scan_date: "2026-12-21",
    ratings: SNAPSHOT.ratings.map((rating) => ({
      ...rating,
      adjustment: null,
      final: 33,
    })),
    best_strategy: null,
    message: null,
  },
  splits: [],
  alerts: [],
  notices: [],
}

/** A split that may have been something else, not applied until the user decides. */
export const DOUBTFUL: Split = {
  date: "2026-06-29",
  new_shares: 9535,
  old_shares: 10000,
  ratio_text: "0.9535:1",
  is_doubtful: true,
  applied: false,
  decided_by_user: false,
  is_waiting: true,
  sentence: "This can be a spin-off.",
}

/**
 * An open position in a stock outside the scan: no price, no index, a doubtful split, and a
 * purchase recorded after the fact.
 */
export const UNPRICED: Position = {
  ...HELD,
  id: 21,
  ticker: "ZZZ",
  name: "ZZZ",
  valuation: null,
  realised: 30,
  realised_return: 0.3,
  index: {
    figures: null,
    plain_return: null,
    until: null,
    difference: null,
    problem: "No price of the index on the day of the purchase.",
  },
  purchases: [
    {
      transaction_id: 21,
      date: "2026-06-01",
      snapshot: {
        ...SNAPSHOT,
        state: "not_in_scan",
        message: "Not a stock of that scan.",
        date_note: "Recorded after the fact.",
        ratings: [],
        best_strategy: null,
        signals: [],
        warnings: null,
        quality: null,
        invalidation: null,
        outlook: null,
        strategy: null,
      },
      plan: null,
      invalidation: null,
    },
  ],
  ratings_now: {
    scan_date: "2026-12-21",
    ratings: [],
    best_strategy: null,
    message: "Not rated in the newest scan.",
  },
  splits: [DOUBTFUL],
  notices: ["No price of ZZZ is cached.", "1 split of ZZZ was not applied."],
}

/** A position that was sold completely. */
export const SOLD: Position = {
  ...HELD,
  id: 31,
  ticker: "BBB",
  name: "Beta Bank",
  is_open: false,
  closed_on: "2026-12-15",
  days_held: 14,
  shares: 0,
  average_cost: null,
  cost_basis: 0,
  valuation: null,
  total_cost: 400,
  total_proceeds: 460,
  realised: 60,
  realised_return: 0.15,
  purchases: [{ ...STOPPED, transaction_id: 31 }],
  ratings_now: null,
}

function transaction(values: Partial<Transaction>): Transaction {
  const merged = {
    id: 11,
    ticker: "AAA",
    kind: "buy" as const,
    date: "2026-12-01",
    price: 100,
    shares: 12.5,
    fees: 1.5,
    note: "",
    created_at: "2026-12-01T10:00:00Z",
    changed_at: "2026-12-01T10:00:00Z",
    money: 1251.5,
    ...values,
  }
  return {
    split_adjusted_shares: merged.shares,
    split_adjusted_price: merged.price,
    ...merged,
  }
}

export const PURCHASE = transaction({ note: "first try" })
export const SALE = transaction({
  id: 12,
  kind: "sell",
  date: "2026-12-10",
  shares: 2,
  price: 97,
  money: 192.5,
})

/** Records that do not add up. */
export const BROKEN: BrokenHistory = {
  ticker: "QQQQ",
  problem: "On 2026-12-10 more shares of QQQQ would be sold than were held.",
  transactions: [
    transaction({ id: 41, ticker: "QQQQ" }),
    transaction({ id: 42, ticker: "QQQQ", kind: "sell", date: "2026-12-10" }),
  ],
  splits: [{ ...DOUBTFUL, sentence: "A split of QQQQ." }],
}

export const EMPTY_PORTFOLIO: Portfolio = {
  today: "2026-12-21",
  currency: "USD",
  benchmark: "SPY",
  open_positions: [],
  closed_positions: [],
  broken: [],
  totals: {
    invested: 0,
    value: 0,
    unrealised: 0,
    unrealised_return: null,
    realised: 0,
    index: null,
    index_difference: null,
    without_price: [],
    left_out: [],
    waiting_splits: [],
  },
  notes: NOTES,
}

/** Everything at once. */
export const PORTFOLIO: Portfolio = {
  ...EMPTY_PORTFOLIO,
  open_positions: [HELD, UNPRICED],
  closed_positions: [SOLD],
  broken: [BROKEN],
  totals: {
    invested: 1250.25,
    value: 1125.75,
    unrealised: -124.5,
    unrealised_return: -0.0996,
    realised: 90,
    index: {
      paid_in: 1650,
      paid_out: 400,
      value: 1300,
      result: 50,
      result_return: 0.03,
    },
    index_difference: -84.5,
    without_price: ["ZZZ"],
    left_out: ["The value leaves out ZZZ: no price."],
    waiting_splits: [
      "1 split of ZZZ was not applied.",
      "1 split of QQQQ was not applied.",
    ],
  },
}

/** The portfolio with one stock that is held. */
export const ONE_HELD: Portfolio = {
  ...EMPTY_PORTFOLIO,
  open_positions: [HELD],
}

/** The page of one position. */
export function fakeDetails(
  position: Position,
  transactions: Transaction[] = [PURCHASE]
): PositionDetails {
  return {
    today: "2026-12-21",
    currency: "USD",
    benchmark: "SPY",
    position,
    movements: transactions.map((entry) => ({
      transaction: entry,
      shares_after: 10.5,
      cost_after: 1050,
      average_cost: 100.12,
      sold_cost: entry.kind === "sell" ? 200 : null,
      realised: entry.kind === "sell" ? -7.5 : null,
    })),
    notes: NOTES,
  }
}

export const PREFILL: PortfolioPrefill = {
  ticker: "AAA",
  name: "Alpha Works",
  today: "2026-12-21",
  price: 1250.5,
  price_date: "2026-12-18",
  best_strategy: "short_term",
  shares_held: 12.5,
}
