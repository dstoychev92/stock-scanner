/** Stocks for the tests. */

import type { ExcludedStock, Scan, ScanRow, SubjectRef } from "@/api/types"
import { rating, SCAN } from "./fakeApi"

const NO_SCORES = {
  trend: 0,
  breakout: 0,
  pullback: 0,
  momentum: 0,
  volume: 0,
  relative_strength: 0,
  entry: 0,
}

/** The combination of groups, the lower limits of both rating bands, and the signals. */
function subjects(
  groups: string,
  allGroups: number,
  bestEntry: number,
  signals: string[]
): SubjectRef[] {
  return [
    { kind: "groups", key: groups },
    { kind: "band", key: `all_groups:${allGroups}` },
    { kind: "band", key: `best_entry:${bestEntry}` },
    ...signals.map((key) => ({ kind: "signal" as const, key })),
  ]
}

/** In the order of "All groups". By "Best entry" it is CCC, AAA, then BBB and BRK.B. */
export const ROWS: ScanRow[] = [
  {
    ticker: "AAA",
    name: "Alpha Works",
    sector: "Energy",
    close: 1250.5,
    ratings: {
      all_groups: {
        ...rating(1, 59.72, 8.33),
        contributions: {
          trend: 12.5,
          breakout: 0,
          pullback: 16.67,
          momentum: 5.55,
          volume: 16.67,
          relative_strength: 8.33,
        },
      },
      best_entry: {
        ...rating(2, 62.5, -4.2),
        contributions: {
          trend: 18.75,
          entry: 25,
          volume: 12.5,
          relative_strength: 6.25,
        },
        entry_group: "pullback",
      },
    },
    group_scores: { ...NO_SCORES, trend: 50, pullback: 100, volume: 100 },
    // Not in the order of the groups.
    signals: ["V1", "P1", "T1"],
    details: {
      sma20: 1201.456,
      obv: 270_721_900,
      swing_low: null,
      swing_high: 1300,
      breakout_level: null,
      m3_above_zero: true,
    },
    backtest_subjects: subjects("trend+pullback+volume", 50, 60, [
      "T1",
      "P1",
      "V1",
    ]),
  },
  {
    ticker: "CCC",
    name: "Copper",
    sector: "Materials",
    close: 20,
    ratings: {
      all_groups: rating(2, 50 - 1e-10, null),
      best_entry: rating(1, 75),
    },
    group_scores: { ...NO_SCORES, trend: 50 },
    signals: ["T1"],
    details: {},
    backtest_subjects: subjects("trend", 50, 70, ["T1"]),
  },
  {
    ticker: "BRK.B",
    name: "Berkshire",
    sector: "Energy",
    close: 500,
    ratings: { all_groups: rating(3, 25), best_entry: rating(3, 25) },
    group_scores: { ...NO_SCORES, volume: 100 },
    signals: ["V1"],
    details: {},
    backtest_subjects: subjects("volume", 20, 20, ["V1"]),
  },
  {
    ticker: "BBB",
    name: "Beta alphabet",
    sector: "Utilities",
    close: 20,
    ratings: { all_groups: rating(4, 0), best_entry: rating(3, 25) },
    group_scores: NO_SCORES,
    signals: [],
    details: {},
    backtest_subjects: subjects("none", 0, 20, []),
  },
]

export const EXCLUDED: ExcludedStock[] = [
  {
    ticker: "XXX",
    name: "Xeno",
    sector: "Energy",
    close: 4,
    reasons: ["price", "no_data"],
  },
  {
    ticker: "YYY",
    name: "Yonder",
    sector: "Industrials",
    close: null,
    reasons: ["no_data"],
  },
]

export const STOCKS: Scan = { ...SCAN, rows: ROWS, excluded: EXCLUDED }
