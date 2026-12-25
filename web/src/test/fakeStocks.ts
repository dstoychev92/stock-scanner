/** Stocks for the tests. */

import type {
  ExcludedStock,
  Quality,
  Rating,
  Scan,
  ScanRow,
  SubjectRef,
} from "@/api/types"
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

/** The two parts of a rating whose stock has a quality rating. */
function parts(timing: number, quality: number) {
  const points = { timing_points: 0.6 * timing, quality_points: 0.4 * quality }
  return {
    timing,
    timing_only: false,
    buy: points.timing_points + points.quality_points,
    ...points,
  } satisfies Partial<Rating>
}

const NOT_AVAILABLE = {
  value: null,
  score: null,
  scope: null,
  group_size: null,
  loss: false,
}

const DOWNLOADED = {
  total: 4,
  fetched_at: "2026-12-22T14:44:00Z",
  quarter: "2026-09-30",
  fiscal_year: "2025-12-31",
}

const ALL_FIGURES: Quality = {
  ...DOWNLOADED,
  rating: 50,
  color: "rgb(9, 200, 90)",
  available: 4,
  figures: {
    revenue_growth: ranked(12.5, 75, "preset", 1400),
    free_cash_flow: ranked(1, 60, "sector", 60),
    debt: ranked(0.2, 40, "sector", 60),
    pe: ranked(25.5, 25, "sector", 55),
  },
  sector_pe: 20,
  pe_to_sector: 1.275,
}

/** A company with a loss, one figure that is missing and too small a sector. */
const A_LOSS: Quality = {
  ...DOWNLOADED,
  rating: 80,
  color: "rgb(8, 200, 90)",
  available: 3,
  figures: {
    revenue_growth: NOT_AVAILABLE,
    free_cash_flow: ranked(-1, 10, "preset", 1400),
    debt: ranked(0, 100, "sector", 12),
    pe: { value: null, score: 0, scope: "sector", group_size: 12, loss: true },
  },
  sector_pe: null,
  pe_to_sector: null,
}

function ranked(
  value: number,
  score: number,
  scope: "preset" | "sector",
  size: number
) {
  return { value, score, scope, group_size: size, loss: false }
}

/** AAA and CCC have a quality rating and an explanation (that of CCC is a sample); the others are timing-only. In the order of "All groups". By "Best entry" it is CCC, AAA, then BBB and BRK.B. */
export const ROWS: ScanRow[] = [
  {
    ticker: "AAA",
    name: "Alpha Works",
    sector: "Energy",
    close: 1250.5,
    ratings: {
      all_groups: {
        ...rating(1, 0, 8.33),
        ...parts(59.72, 50),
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
        ...rating(2, 0, -4.2),
        ...parts(62.5, 50),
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
    chance: null,
    chance_rank: null,
    backtest_subjects: subjects("trend+pullback+volume", 50, 60, [
      "T1",
      "P1",
      "V1",
    ]),
    quality: ALL_FIGURES,
    timing_only_reason: null,
    earnings: { date: "2026-12-24", sessions: 3, soon: true },
    invalidation: { price: 1201.456, name: "20-day average" },
    explanation: { state: "written", is_sample: false, points: -10 },
  },
  {
    ticker: "CCC",
    name: "Copper",
    sector: "Materials",
    close: 20,
    ratings: {
      all_groups: { ...rating(2, 0, null), ...parts(30 - 1e-10, 80) },
      best_entry: { ...rating(1, 0), ...parts(75, 80) },
    },
    group_scores: { ...NO_SCORES, trend: 50 },
    signals: ["T1"],
    details: {},
    chance: null,
    chance_rank: null,
    backtest_subjects: subjects("trend", 50, 70, ["T1"]),
    quality: A_LOSS,
    timing_only_reason: null,
    earnings: { date: "2027-02-10", sessions: 34, soon: false },
    invalidation: { price: 18, name: "Swing low" },
    explanation: { state: "written", is_sample: true, points: 0 },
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
    chance: null,
    chance_rank: null,
    backtest_subjects: subjects("volume", 20, 20, ["V1"]),
    quality: null,
    timing_only_reason: "None are stored.",
    earnings: { date: null, sessions: null, soon: false },
    invalidation: { price: 450, name: "Swing low" },
    explanation: { state: "failed", is_sample: false, points: null },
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
    chance: null,
    chance_rank: null,
    backtest_subjects: subjects("none", 0, 20, []),
    quality: { ...A_LOSS, rating: null, color: null, available: 1 },
    timing_only_reason: "Only 1 of 4 figures.",
    earnings: null,
    invalidation: null,
    explanation: null,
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

export const STOCKS: Scan = {
  ...SCAN,
  timing_only: false,
  timing_only_count: 2,
  rows: ROWS,
  excluded: EXCLUDED,
}
