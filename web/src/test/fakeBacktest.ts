/** A small backtest for the tests. It fits the stocks in `fakeStocks.ts`. */

import type {
  Backtest,
  RatingCheck,
  Regime,
  Statistic,
  Strategy,
  Subject,
} from "@/api/types"

const HORIZONS = [5, 20]
/** Only the long-term rating has figures over 60 sessions. */
const CHECK_HORIZONS = {
  short_term: [5],
  medium_term: [20],
  long_term: [20, 60],
}
const REGIMES: Regime[] = ["all", "market_high", "market_low"]

/**
 * The subjects with their cases and mean return, over 20 sessions and all days. Other
 * horizons and days have the same figures plus an amount, see `EXTRA`.
 */
const SUBJECTS: [Subject, cases: number, mean: number][] = [
  [subject("baseline", "all", "Baseline (all rated stocks)"), 12_345, 0.0104],
  [subject("benchmark", "all", "SPY itself"), 2492, 0.0112],
  [signal("T1", "Uptrend"), 800, 0.0057],
  [signal("T2", "Cross"), 29, 0.77],
  [signal("P1", "Dip"), 500, 0.0204],
  [signal("V1", "Heavy"), 700, 0.0031],
  [warning("W1", "Downtrend"), 600, 0.0218],
  [warning("W2", "Breakdown"), 12, 0.77],
  [subject("groups", "none", "No active signal"), 5000, 0.016],
  [subject("groups", "trend", "Trend"), 40, 0.0074],
  [subject("groups", "volume", "Volume"), 12, 0.77],
  [
    subject("groups", "trend+pullback+volume", "Trend + Pullback + Volume"),
    300,
    0.0048,
  ],
  [subject("groups", "breakout", "Breakout"), 0, 0.77],
  [band("long_term", 0), 9000, 0.0128],
  [band("long_term", 20), 400, 0.0091],
  [band("long_term", 50), 90, 0.0054],
  [band("medium_term", 20), 9000, 0.0062],
  [band("medium_term", 60), 400, 0.0054],
  [band("medium_term", 70), 3, 0.77],
]
const EXTRA = { 5: 0.1, market_high: 0.2, market_low: 0.4 }

function subject(kind: Subject["kind"], key: string, name: string): Subject {
  return { kind, key, name, signal: null, strategy: null, past: null }
}

function signal(id: string, name: string): Subject {
  return { ...subject("signal", id, name), signal: id, past: `After ${id}.` }
}

function warning(id: string, name: string): Subject {
  return { ...signal(id, name), kind: "warning" }
}

function band(strategy: Strategy, lower: number): Subject {
  const name = `${lower} to under ${lower + 10}`
  return { ...subject("band", `${strategy}:${lower}`, name), strategy }
}

function statistic(
  { kind, key }: Subject,
  horizon: number,
  regime: Regime,
  cases: number,
  mean: number
): Statistic {
  const known = cases >= 30
  const compared = known && kind !== "benchmark"
  const extra =
    (horizon === 5 ? EXTRA[5] : 0) + (regime === "all" ? 0 : EXTRA[regime])
  return {
    subject: { kind, key },
    horizon,
    regime,
    cases,
    stocks: Math.min(cases, 1459),
    enough_cases: known,
    mean_return: known ? mean + extra : null,
    mean_over_baseline: known ? mean - 0.0104 : null,
    mean_excess_return: compared ? mean - 0.0112 : null,
    median_return: known ? 0.0086 : null,
    positive_share: known ? 0.5425 : null,
    beat_benchmark_share: compared ? 0.4788 : null,
    mean_drop: known ? -0.073 : null,
    benchmark_mean_return: known ? 0.0112 : null,
  }
}

/** Confirmed only for "Short-term". */
function check(
  strategy: Strategy,
  horizon: number,
  regime: Regime
): RatingCheck {
  const isConfirmed = strategy === "short_term"
  const about = `${strategy}, ${horizon}, ${regime}`
  return {
    strategy,
    horizon,
    is_main: CHECK_HORIZONS[strategy][0] === horizon,
    regime,
    outcome: isConfirmed ? "confirmed" : "not_confirmed",
    label: isConfirmed
      ? "Confirmed by the backtest"
      : "Not confirmed by the backtest",
    sentence: `The check of ${about}.`,
    validations: [
      {
        measure: "mean_return",
        correlation: isConfirmed ? 1 : -0.857,
        verdict: isConfirmed ? "better" : "worse",
        sentence: `By mean return: ${about}.`,
      },
      {
        measure: "mean_excess_return",
        correlation: isConfirmed ? 0.9 : null,
        verdict: isConfirmed ? "better" : "unknown",
        sentence: `By return over SPY: ${about}.`,
      },
    ],
  }
}

export const BACKTEST: Backtest = {
  as_of: "2026-12-21",
  created_at: "2026-12-23T14:45:00Z",
  preset: "sp1500",
  definition: {
    horizons: HORIZONS,
    check_horizons: CHECK_HORIZONS,
    default_horizon: 20,
    band_width: 10,
    min_cases: 30,
    market_threshold: 50,
    benchmark: "SPY",
  },
  notes: ["Failed companies are missing.", "Cases overlap.", "Only the past."],
  too_few_cases: "fewer than 30 cases",
  regimes: [
    { id: "all", name: "All days", today_name: "All days" },
    { id: "market_high", name: "Good days", today_name: "Like today, good" },
    { id: "market_low", name: "Bad days", today_name: "Like today, bad" },
  ],
  measures: [
    { id: "mean_return", name: "mean return" },
    { id: "mean_excess_return", name: "return over SPY" },
  ],
  subjects: SUBJECTS.map(([entry]) => entry),
  statistics: [...HORIZONS, 60].flatMap((horizon) =>
    REGIMES.flatMap((regime) =>
      SUBJECTS.filter(
        ([{ kind, strategy }]) =>
          horizon !== 60 ||
          kind === "baseline" ||
          kind === "benchmark" ||
          strategy === "long_term"
      ).map(([entry, cases, mean]) =>
        statistic(entry, horizon, regime, cases, mean)
      )
    )
  ),
  checks: (["short_term", "medium_term", "long_term"] as const).flatMap(
    (strategy) =>
      CHECK_HORIZONS[strategy].flatMap((horizon) =>
        REGIMES.map((regime) => check(strategy, horizon, regime))
      )
  ),
}
