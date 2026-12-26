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
}

/** The combination of groups, the lower limits of the rating bands (medium- and long-term), and the signals. */
function subjects(
  groups: string,
  long: number,
  medium: number,
  signals: string[]
): SubjectRef[] {
  return [
    { kind: "groups", key: groups },
    { kind: "band", key: `medium_term:${medium}` },
    { kind: "band", key: `long_term:${long}` },
    ...signals.map((key) => ({ kind: "signal" as const, key })),
  ]
}

/** The parts of a rating whose stock has a quality rating, which counts 40%. */
function parts(signs: number, quality: number, components = {}) {
  const points = 0.4 * quality
  return {
    signs,
    signs_only: false,
    rating: 0.6 * signs + points,
    quality_points: points,
    components,
  } satisfies Partial<Rating>
}

/** A short-term rating: quality has no weight in it, so it never lacks any. */
function short(rank: number, value: number) {
  return { ...rating(rank, value), signs_only: false }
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

/**
 * AAA and CCC have a quality rating and an explanation (that of CCC is a sample); the others are
 * signs only. In the order of the best strategy, which fits none of the last two. By
 * "Medium-term" it is CCC, AAA, then BRK.B and BBB: equal ratings, but BRK.B has the higher mean.
 */
export const ROWS: ScanRow[] = [
  {
    ticker: "AAA",
    name: "Alpha Works",
    sector: "Energy",
    close: 1250.5,
    best: {
      strategy: "short_term",
      rating: 80,
      color: "rgb(5, 200, 90)",
      rank: 1,
      position: 1,
    },
    ratings: {
      short_term: {
        ...short(1, 80),
        components: {
          trigger: { score: 100, points: 50 },
          trend: { score: 60, points: 30 },
        },
      },
      medium_term: {
        ...rating(2, 0, -4.2),
        ...parts(62.5, 50, {
          trend: { score: 50, points: 15 },
          entry: { score: 75, points: 22.5 },
        }),
      },
      long_term: {
        ...rating(1, 0, 8.33),
        ...parts(59.72, 50, {
          long_trend: { score: 50, points: 15 },
          accumulation: { score: 69.44, points: 20.83 },
        }),
      },
    },
    group_scores: { ...NO_SCORES, trend: 50, pullback: 100, volume: 100 },
    // Not in the order of the groups.
    signals: ["V1", "P1", "T1"],
    warnings: [],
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
    quality: ALL_FIGURES,
    no_quality_reason: null,
    earnings: { date: "2026-12-24", sessions: 3, soon: true },
    invalidation: { price: 1201.456, name: "20-day average" },
    explanation: { state: "written", is_sample: false, points: -10 },
    held_since: null,
    unranked: null,
  },
  {
    ticker: "CCC",
    name: "Copper",
    sector: "Materials",
    close: 20,
    best: {
      strategy: "medium_term",
      rating: 77,
      color: "rgb(1, 200, 90)",
      rank: 2,
      position: 2,
    },
    ratings: {
      short_term: short(3, 25),
      medium_term: { ...rating(1, 0), ...parts(75, 80) },
      long_term: { ...rating(2, 0, null), ...parts(30 - 1e-10, 80) },
    },
    group_scores: { ...NO_SCORES, trend: 50 },
    signals: ["T1"],
    warnings: ["W1"],
    details: {},
    backtest_subjects: subjects("trend", 50, 70, ["T1"]),
    quality: A_LOSS,
    no_quality_reason: null,
    earnings: { date: "2027-02-10", sessions: 34, soon: false },
    invalidation: { price: 18, name: "Swing low" },
    explanation: { state: "written", is_sample: true, points: 0 },
    held_since: null,
    unranked: null,
  },
  {
    ticker: "BRK.B",
    name: "Berkshire",
    sector: "Energy",
    close: 500,
    best: { strategy: null, rating: null, color: null, rank: 3, position: 3 },
    ratings: {
      short_term: short(2, 30),
      medium_term: rating(3, 25),
      long_term: rating(3, 25),
    },
    group_scores: { ...NO_SCORES, volume: 100 },
    signals: ["V1"],
    warnings: ["W1", "W2"],
    details: {},
    backtest_subjects: subjects("volume", 20, 20, ["V1"]),
    quality: null,
    no_quality_reason: "None are stored.",
    earnings: { date: null, sessions: null, soon: false },
    invalidation: { price: 450, name: "Swing low" },
    explanation: { state: "failed", is_sample: false, points: null },
    held_since: null,
    unranked: null,
  },
  {
    ticker: "BBB",
    name: "Beta alphabet",
    sector: "Utilities",
    close: 20,
    best: { strategy: null, rating: null, color: null, rank: 4, position: 4 },
    ratings: {
      short_term: short(4, 0),
      medium_term: { ...rating(3, 25), position: 4 },
      long_term: rating(4, 0),
    },
    group_scores: NO_SCORES,
    signals: [],
    warnings: [],
    details: {},
    backtest_subjects: subjects("none", 0, 20, []),
    quality: { ...A_LOSS, rating: null, color: null, available: 1 },
    no_quality_reason: "Only 1 of 4 figures.",
    earnings: null,
    invalidation: null,
    explanation: null,
    held_since: null,
    unranked: null,
  },
]

/**
 * A stock that "Long-term" fits best. Its other two ratings are equal, and one sign of the best
 * strategy is missing.
 */
export const LONG_TERM_STOCK: ScanRow = {
  ticker: "DDD",
  name: "Delta",
  sector: "Energy",
  close: 30,
  best: {
    strategy: "long_term",
    rating: 90,
    color: "rgb(5, 200, 90)",
    rank: 5,
    position: 5,
  },
  ratings: {
    short_term: short(5, 50),
    medium_term: { ...rating(5, 50), signs_only: false },
    long_term: {
      ...rating(5, 90),
      signs_only: false,
      components: {
        long_trend: { score: 100, points: 50 },
        accumulation: { score: 0, points: 0 },
      },
      quality_points: 40,
    },
  },
  group_scores: { ...NO_SCORES, trend: 50 },
  signals: ["T1"],
  warnings: [],
  details: {},
  backtest_subjects: [],
  quality: ALL_FIGURES,
  no_quality_reason: null,
  earnings: null,
  invalidation: null,
  explanation: null,
  held_since: null,
  unranked: null,
}

export const EXCLUDED: ExcludedStock[] = [
  {
    ticker: "XXX",
    name: "Xeno",
    sector: "Energy",
    close: 4,
    reasons: ["price", "no_data"],
    outside_list: false,
    held_since: null,
  },
  {
    ticker: "YYY",
    name: "Yonder",
    sector: "Industrials",
    close: null,
    reasons: ["no_data"],
    outside_list: false,
    held_since: null,
  },
]

export const STOCKS: Scan = {
  ...SCAN,
  signs_only: false,
  signs_only_count: 2,
  rows: ROWS,
  excluded: EXCLUDED,
}
