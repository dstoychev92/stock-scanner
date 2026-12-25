/** The chance of gain for the tests: a stock with and without one, and models. */

import type {
  ChanceCheck,
  ChanceModel,
  ForecastFigures,
  Meta,
  StockChance,
} from "@/api/types"

const EVIDENCE = "Kept as evidence. The check confirms it for no time span."
const TIME = "2026-12-25T13:26:00Z"

/** What the API says about a stock of a scan from before the chance of gain. */
export function noChance(ticker: string): StockChance {
  return {
    ticker,
    scan_date: "2026-12-21",
    evidence: EVIDENCE,
    fitted_at: null,
    fitted_to: null,
    chance: null,
    empty: "This scan has no chances.",
    reasons: [],
  }
}

/** The chance of a stock at two time spans, of which none or the second is confirmed. */
export function fakeChance(ticker: string, isConfirmed = false): StockChance {
  return {
    ...noChance(ticker),
    fitted_at: TIME,
    fitted_to: "2026-12-21",
    empty: null,
    chance: {
      span: null,
      span_name: "None",
      horizons: [
        {
          span: "short",
          horizon: 5,
          chance: 52.4,
          base: 53.4,
          edge: -1,
          confirmed: false,
        },
        {
          span: "medium",
          horizon: 20,
          chance: 57,
          base: 54.5,
          edge: 2.5,
          confirmed: isConfirmed,
        },
      ],
    },
    reasons: [
      {
        span: "short",
        horizon: 5,
        sentence: "The difference means nothing so far.",
        check: "Not confirmed: worse than the normal chance.",
        start: 53,
        contributions: [
          effect("rsi", 68.56, 1.04),
          effect("return_20", 0.386, -0.9),
          effect("uptrend", 1, 0.5),
          effect("since_high", 504, 0.4),
          effect("volume", 1.38, 0.3),
          effect("strength", null, -0.2),
        ],
      },
      {
        span: "medium",
        horizon: 20,
        sentence: isConfirmed ? "The check confirms it." : "It means nothing.",
        check: "About the check.",
        start: 54,
        contributions: [effect("rsi", 68.56, 0.31)],
      },
    ],
  }
}

function effect(feature: string, value: number | null, points: number) {
  return { feature, value, lower: null, upper: null, points }
}

/** The two time spans of the fakes, and features of every unit. */
export const CHANCE_META = {
  spans: [
    { id: "short", name: "Short", description: "About a week.", horizon: 5 },
    {
      id: "medium",
      name: "Medium",
      description: "About a month.",
      horizon: 20,
    },
  ],
  features: [
    feature("rsi", "RSI", "number"),
    feature("return_20", "Return", "percent"),
    feature("uptrend", "Uptrend", "flag"),
    feature("since_high", "Since the high", "sessions"),
    feature("volume", "Volume", "factor"),
    feature("strength", "Strength", "percent"),
  ],
} satisfies Partial<Meta["chance"]>

function feature(
  id: string,
  name: string,
  unit: Meta["chance"]["features"][number]["unit"]
) {
  return { id, name, description: `About ${name}.`, unit }
}

function judgement(cases: number, skill: number) {
  return {
    cases,
    stocks: 1000,
    sessions: 250,
    gain_share: 0.526,
    brier: 0.249786,
    reference_brier: 0.249511,
    skill,
    auc: 0.5,
    within_day_auc: 0.497,
    top_share: 0.53,
    bottom_share: 0.52,
    lowest_chance: 0.51,
    middle_chance: 0.54,
    highest_chance: 0.57,
  }
}

function check(
  span: ChanceCheck["span"],
  name: string,
  horizon: number,
  confirmed: boolean
): ChanceCheck {
  return {
    span,
    name,
    horizon,
    confirmed,
    sentence: `${confirmed ? "Confirmed" : "Not confirmed"}: about ${name}.`,
    failed: confirmed ? [] : ["a smaller error", "a better ranking"],
    base: 0.53,
    fitted_cases: 500_000,
    separate_periods: 80,
    skilled_years: 1,
    separated_years: 1,
    ranked_years: 1,
    pooled: judgement(478_596, confirmed ? 0.0052 : -0.0011),
    years: [
      {
        year: 2020,
        training_cases: 100_000,
        reference: 0.54,
        judgement: judgement(229_981, -0.0032),
      },
      {
        year: 2021,
        training_cases: 160_000,
        reference: 0.54,
        judgement: judgement(248_615, 0.001),
      },
    ],
    bands: [
      { lower: 50, upper: 55, cases: 400, mean_chance: 0.531, gain_share: 0.6 },
      { lower: 55, upper: 60, cases: 87, mean_chance: 0.562, gain_share: 0.52 },
    ],
  }
}

const COUNTS = { logged: 40, scored: 0, waiting: 40, unavailable: 0 }
const NO_FIGURES: ForecastFigures = {
  cases: 0,
  true_share: null,
  mean_probability: null,
  brier_score: null,
  enough_cases: false,
  bands: [],
}
const MISSING = {
  text: "No outcome is known yet.",
  due_text: "The first result can appear after the close of",
  due: "2026-12-29",
}

function returns(cases: number, gains: number, mean: number) {
  return {
    cases,
    stocks: cases,
    sessions: cases,
    gain_share: gains,
    mean_return: mean,
    median_return: mean,
    enough_cases: cases >= 30,
  }
}

function group(
  id: ChanceModel["base_breakouts"]["groups"][number]["group"],
  name: string,
  horizon: number
) {
  return {
    group: id,
    name,
    horizon,
    total: returns(7000, 0.488, 0.12 + horizon),
    years: [{ year: 2021, returns: returns(20, 0.55, 0.35) }],
  }
}

function groups(horizon: number) {
  const all = group("all", "All rated stocks", horizon)
  const first = { year: 2020, returns: returns(6000, 0.63, 1.05) }
  return [
    { ...all, years: [first, ...all.years] },
    group("base_breakouts", "Breakout from a base", horizon),
  ]
}

/** A model without a confirmed time span and without a scored chance. */
export const CHANCE_MODEL: ChanceModel = {
  evidence: EVIDENCE,
  fitted_at: TIME,
  first_date: "2017-12-19",
  fitted_to: "2026-12-21",
  preset: "sp1500",
  in_use: true,
  refit_due: false,
  next_fit_at: "2027-01-24T13:26:00Z",
  next_fit: "The first scan run from 2027-01-24 on fits it again.",
  notes: ["Cases overlap a lot."],
  horizons: [
    check("short", "Short", 5, false),
    check("medium", "Medium", 20, false),
  ],
  fits: {
    name: "The check at each fit",
    description: "How it came out each time.",
    items: [
      {
        id: 1,
        fitted_at: TIME,
        fitted_to: "2026-12-21",
        horizons: [
          {
            span: "short",
            horizon: 5,
            confirmed: false,
            skill: -0.0011,
            within_day_auc: 0.497,
          },
          {
            span: "medium",
            horizon: 20,
            confirmed: false,
            skill: null,
            within_day_auc: null,
          },
        ],
      },
    ],
  },
  scoring: {
    name: "Logged chances",
    description: "Against what happened.",
    halves: "Above and below the median.",
    too_few_cases: "fewer than 30 cases",
    counts: { ...COUNTS, horizon: null, next_due: "2026-12-29" },
    missing: MISSING,
    horizons: [
      {
        span: "short",
        name: "Short",
        horizon: 5,
        counts: { ...COUNTS, horizon: 5, next_due: "2026-12-29" },
        chances: NO_FIGURES,
        normal: NO_FIGURES,
        upper: { cases: 0, gain_share: null, enough_cases: false },
        lower: { cases: 0, gain_share: null, enough_cases: false },
        missing: MISSING,
      },
    ],
    notes: ["Only the first logged one counts."],
  },
  base_breakouts: {
    title: "Breakouts from a long low base",
    description: "What counts as one.",
    note: "Not a forecast.",
    groups: [...groups(5), ...groups(20)],
  },
}

/** A model whose medium time span is confirmed. */
export const CONFIRMED_MODEL: ChanceModel = {
  ...CHANCE_MODEL,
  evidence: "Confirmed only for: medium.",
  horizons: [
    check("short", "Short", 5, false),
    check("medium", "Medium", 20, true),
  ],
}

/** The same scoring once some outcomes are known, too few to judge by. */
export const SCORED: ChanceModel["scoring"] = {
  ...CHANCE_MODEL.scoring,
  missing: null,
  horizons: CHANCE_MODEL.scoring.horizons.map((entry) => ({
    ...entry,
    counts: { ...entry.counts, scored: 12, waiting: 28 },
    chances: {
      cases: 12,
      true_share: 0.5,
      mean_probability: 0.53,
      brier_score: 0.251,
      enough_cases: false,
      bands: [
        {
          name: "50 to under 60%",
          lower: 50,
          upper: 60,
          cases: 12,
          true_share: 0.5,
          enough_cases: false,
        },
      ],
    },
    normal: {
      ...NO_FIGURES,
      cases: 12,
      true_share: 0.5,
      mean_probability: 0.53,
      brier_score: 0.249,
    },
    upper: { cases: 6, gain_share: 0.667, enough_cases: false },
    lower: { cases: 6, gain_share: 0.333, enough_cases: false },
    missing: null,
  })),
}
