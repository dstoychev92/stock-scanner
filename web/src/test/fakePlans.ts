/** The plans of a stock for the tests, and the test of their rules on past prices. */

import type {
  Meta,
  PlanFigures,
  PlanLevel,
  PlanTest,
  PlanTests,
  PlanTestSummary,
  ReturnFigures,
  StockPlan,
  StockPlans,
  Strategy,
  TradeFigures,
} from "@/api/types"

export const PLANS_META: Meta["plans"] = {
  plans: [
    {
      id: "short_term",
      name: "Short-term plan",
      test_notes: ["Past prices."],
    },
    {
      id: "medium_term",
      name: "Medium-term plan",
      test_notes: ["Past prices."],
    },
    {
      id: "long_term",
      name: "Long-term plan",
      test_notes: ["Past prices."],
    },
  ],
  levels: [
    { id: "buy_limit", name: "Buy limit" },
    { id: "stop", name: "Stop-loss" },
    { id: "target", name: "Sell level" },
    { id: "exit_level", name: "Exit level" },
  ],
  exit_reasons: [
    { id: "target", name: "at the sell level" },
    { id: "stop", name: "at the stop-loss" },
    { id: "time_limit", name: "at the time limit" },
    { id: "moving_exit", name: "after a close below the exit level" },
  ],
  not_fitting: "Only what the rules would say.",
  notes: ["No advice and no forecast."],
}

const LEVELS: Record<PlanLevel["id"], PlanLevel> = {
  buy_limit: level("buy_limit", "Buy limit", 102, 0.02),
  stop: level("stop", "Stop-loss", 94, -0.06),
  target: level("target", "Sell level", 119.3, 0.193),
  exit_level: level("exit_level", "Exit level", 88.1, -0.119),
}

function level(
  id: PlanLevel["id"],
  name: string,
  price: number,
  change: number
): PlanLevel {
  return { id, name, price, change, rule: `The rule of the ${name}.` }
}

function returns(
  trades: number,
  mean: number,
  tail: number,
  enough = true
): ReturnFigures {
  return {
    trades,
    enough_trades: enough,
    gain_share: 0.472,
    mean_return: mean,
    median_return: -0.005,
    worst: -0.44,
    best: 0.925,
    low_tail: tail,
    high_tail: 0.098,
  }
}

const NO_TRADES: ReturnFigures = {
  trades: 0,
  enough_trades: false,
  gain_share: null,
  mean_return: null,
  median_return: null,
  worst: null,
  best: null,
  low_tail: null,
  high_tail: null,
}

function ended(
  strategy: Strategy,
  trades: number,
  enough = true
): TradeFigures {
  const isLong = strategy === "long_term"
  return {
    ...returns(trades, 0.001, -0.081, enough),
    mean_r: isLong ? null : 0.014,
    mean_sessions: 7.4,
    median_sessions: 9.5,
    exit_shares: isLong
      ? { moving_exit: 1 }
      : { stop: 0.361, target: 0.138, time_limit: 0.5 },
  }
}

function comparison(strategy: Strategy, trades: number, enough = true) {
  return {
    text: `The ${strategy} plan returned less than holding on average, and its worst were milder.`,
    plan: returns(trades, 0.001, -0.081, enough),
    holding: returns(trades, 0.0024, -0.106, enough),
  }
}

const TOO_FEW = "fewer than 30 trades"

/** The test in short that comes with a plan. */
export function fakeTestSummary(
  strategy: Strategy,
  enough = true
): PlanTestSummary {
  const trades = enough ? 96_963 : 12
  return {
    first_day: "2017-12-19",
    as_of: "2026-12-21",
    holding_sessions: 10,
    tail_share: 0.05,
    too_few: TOO_FEW,
    notes: ["Stocks move together."],
    closed: ended(strategy, trades + 1, enough),
    comparison: comparison(strategy, trades, enough),
  }
}

/** A plan with a stop-loss, a sell level and a time limit; it fits and is tested. */
export function fakePlan(
  strategy: Strategy,
  change: Partial<StockPlan> = {}
): StockPlan {
  const isLong = strategy === "long_term"
  return {
    strategy,
    name: PLANS_META.plans.find(({ id }) => id === strategy)?.name ?? strategy,
    rating: 80,
    color: "rgb(1, 200, 90)",
    fits: true,
    fits_text: "the strategy fits",
    day: "2026-12-21",
    reference_price: 100,
    no_plan: null,
    no_plan_text: null,
    levels: isLong
      ? [LEVELS.buy_limit, LEVELS.exit_level]
      : [LEVELS.buy_limit, LEVELS.stop, LEVELS.target],
    stop_adjustment: null,
    target_at_high: false,
    max_sessions: isLong ? null : 10,
    time_limit_rule: isLong ? null : "Then sell at the close.",
    risk: isLong ? 0.119 : 0.06,
    reward: isLong ? null : 0.193,
    reward_to_risk: isLong ? null : 3.2,
    test: fakeTestSummary(strategy),
    ...change,
  }
}

/** What a plan of a strategy that does not fit differs in. */
export const NOT_FITTING = {
  rating: 59.87,
  fits: false,
  fits_text: "the strategy does not fit",
} satisfies Partial<StockPlan>

/** Without levels, because the stock is not in an uptrend. */
export const NO_PLAN = {
  ...NOT_FITTING,
  rating: 22,
  no_plan: "below_long_average",
  no_plan_text: "No plan: the stock is not in a long-term uptrend.",
  levels: [],
  max_sessions: null,
  time_limit_rule: null,
  risk: null,
  reward: null,
  reward_to_risk: null,
} satisfies Partial<StockPlan>

/** The plans of a stock: short-term fits, medium-term does not, long-term has the moving exit. */
export function fakePlans(
  ticker: string,
  change: Partial<StockPlans> = {}
): StockPlans {
  return {
    ticker,
    scan_date: "2026-12-21",
    old_prices: null,
    no_test: null,
    plans: [
      fakePlan("short_term"),
      fakePlan("medium_term", NOT_FITTING),
      fakePlan("long_term"),
    ],
    ...change,
  }
}

function figures(
  strategy: Strategy,
  trades: number,
  enough = true
): PlanFigures {
  return {
    counts: {
      signals: trades + 360,
      trades,
      ran_away: 50,
      no_plan: 7,
      ignored: 300,
      waiting: 3,
    },
    stocks: 1437,
    entry_days: 2262,
    closed: ended(strategy, trades - 1, enough),
    open: returns(1, 0.0096, 0.01, false),
    comparison: comparison(strategy, trades, enough),
  }
}

function fakeTest(strategy: Strategy, name: string): PlanTest {
  return {
    strategy,
    name,
    first_day: "2017-12-19",
    as_of: "2026-12-21",
    holding_sessions: 10,
    cost_per_side: 0.0005,
    tail_share: 0.05,
    min_trades: 30,
    min_rating: 60,
    too_few: TOO_FEW,
    overall: {
      year: null,
      chosen: figures(strategy, 97_310),
      any_stock: figures(strategy, 461_556),
    },
    years: [
      {
        year: 2017,
        chosen: figures(strategy, 12, false),
        any_stock: figures(strategy, 1173),
      },
      {
        year: 2018,
        chosen: {
          ...figures(strategy, 8000),
          comparison: {
            ...comparison(strategy, 8000),
            holding: returns(8000, -0.0031, -0.12),
          },
        },
        any_stock: figures(strategy, 40_000),
      },
      {
        year: 2026,
        chosen: {
          ...figures(strategy, 40),
          comparison: { text: "", plan: NO_TRADES, holding: NO_TRADES },
        },
        any_stock: figures(strategy, 900),
      },
    ],
    notes: [`About the test of the ${name}.`],
  }
}

/** The whole tests of the three plans. */
export const PLAN_TESTS: PlanTests = {
  created_at: "2026-12-25T14:45:00Z",
  tests: PLANS_META.plans.map(({ id, name }) => fakeTest(id, name)),
}
