/** Track records and logged outlooks for the tests. */

import type {
  ForecastFigures,
  HistoryEntry,
  LoggedOutlook,
  LoggedOutlooks,
  LogSource,
  MissingFigures,
  OutlookCounts,
  StockHistory,
  TrackRecord,
} from "@/api/types"

const HORIZONS = [null, 5, 20]
const described = (name: string) => ({ name, description: `About ${name}.` })

function counts(horizon: number | null, logged: number): OutlookCounts {
  return {
    horizon,
    logged,
    scored: 0,
    waiting: logged,
    unavailable: 0,
    next_due: logged > 0 ? "2026-12-29" : null,
  }
}

/** Figures of which `cases` are in the band from 60 on, and none in the other. */
export function figures(cases: number, share = 0.5): ForecastFigures {
  const known = cases > 0
  return {
    cases,
    true_share: known ? share : null,
    mean_probability: known ? 0.65 : null,
    brier_score: known ? 0.2425 : null,
    enough_cases: cases >= 30,
    bands: [
      {
        name: "50 to under 60%",
        lower: 50,
        upper: 60,
        cases: 0,
        true_share: null,
        enough_cases: false,
      },
      {
        name: "60 to under 70%",
        lower: 60,
        upper: 70,
        cases,
        true_share: known ? share : null,
        enough_cases: cases >= 30,
      },
    ],
  }
}

const NONE_LOGGED: MissingFigures = {
  text: "No outlooks are logged yet.",
  due_text: null,
  due: null,
}
const WAITING: MissingFigures = {
  text: "Logged base rates: 66.",
  due_text: "The first result can appear after",
  due: "2026-12-29",
}

/** Only samples are logged and no outcome is known. */
export const NOTHING_SCORED: TrackRecord = {
  horizons: [
    { horizon: null, name: "All horizons" },
    { horizon: 5, name: "5 sessions" },
    { horizon: 20, name: "20 sessions" },
  ],
  figures: [
    { id: "cases", ...described("Cases") },
    { id: "true_share", ...described("Came true") },
    { id: "mean_probability", ...described("Mean stated") },
    { id: "brier_score", ...described("Brier score") },
    { id: "bands", ...described("Calibration") },
  ],
  texts: {
    status: described("Status"),
    comparison: described("Comparison"),
    calibration: described("Calibration"),
    base_rate_alone: described("Base rate alone"),
    adjustment: described("News adjustment"),
    logged: described("Logged outlooks"),
    outlook_counts: "Outlooks of AI models",
    base_rate_counts: "Base rates",
    model: "AI model",
    base_rate: described("Base rate on the same cases"),
    too_few_cases: { name: "too few", description: "Fewer than 30 cases." },
  },
  notes: ["Only going forward.", "Samples never count."],
  outlook_counts: HORIZONS.map((horizon) => counts(horizon, 0)),
  base_rate_counts: HORIZONS.map((horizon) =>
    counts(horizon, horizon === null ? 44 : 22)
  ),
  late: null,
  models: [
    {
      id: "all",
      name: "All AI models",
      comparisons: HORIZONS.map((horizon) => ({
        horizon,
        model: figures(0),
        base_rate: figures(0),
        missing: NONE_LOGGED,
      })),
    },
  ],
  base_rate_alone: HORIZONS.map((horizon) => ({
    horizon,
    figures: figures(0),
    missing: WAITING,
  })),
  adjustment: {
    horizon_name: "20 sessions",
    groups: [],
    correlations: [],
    correlation_text: "The adjustments helped if the final one is higher.",
    missing: { ...NONE_LOGGED, text: "No adjustments are logged yet." },
  },
}

/** 40 cases over 5 sessions and none over 20 of model A; 3 cases of model B. */
function comparisons(five: number, share: number) {
  return HORIZONS.map((horizon) => {
    const cases = horizon === 20 ? 0 : five
    return {
      horizon,
      model: figures(cases, share),
      base_rate: figures(cases, 0.6),
      missing: cases > 0 ? null : NONE_LOGGED,
    }
  })
}

export const SCORED: TrackRecord = {
  ...NOTHING_SCORED,
  late: "Logged late: 2.",
  models: [
    { id: "all", name: "All AI models", comparisons: comparisons(43, 0.55) },
    { id: "x/a", name: "Model A", comparisons: comparisons(40, 0.575) },
    { id: "x/b", name: "Model B", comparisons: comparisons(3, 1 / 3) },
  ],
  base_rate_alone: HORIZONS.map((horizon) => ({
    horizon,
    figures: figures(horizon === 20 ? 0 : 90, 0.52),
    missing: horizon === 20 ? WAITING : null,
  })),
  adjustment: {
    ...NOTHING_SCORED.adjustment,
    groups: [
      {
        name: "Below zero",
        cases: 4,
        mean_return: -0.0125,
        gain_share: 0.25,
        enough_cases: false,
      },
      {
        name: "Above zero",
        cases: 36,
        mean_return: 0.02,
        gain_share: 0.6,
        enough_cases: true,
      },
    ],
    correlations: [
      {
        id: "long_term",
        name: "Long-term",
        cases: 40,
        base: 0.1,
        final: 0.25,
        enough_cases: true,
      },
      {
        id: "medium_term",
        name: "Medium-term",
        cases: 40,
        base: null,
        final: -0.05,
        enough_cases: true,
      },
    ],
    missing: null,
  },
}

export const FROM_A_RUN: LogSource = {
  id: "daily_run",
  name: "A run",
  mark: null,
}
export const FROM_A_CHECK: LogSource = {
  id: "check_on_demand",
  name: "From a check on demand",
  mark: "CHECK",
}

/** An outlook of an AI model that is not decided yet. */
export const OUTLOOK: LoggedOutlook = {
  id: 1,
  scan_date: "2026-12-21",
  logged_at: "2026-12-21T22:00:00Z",
  ticker: "AAA",
  name: "Alpha Works",
  source: FROM_A_RUN,
  model: "Model A",
  is_sample: false,
  outlook: {
    sentence: "65% that the close 20 sessions later is above that day's close.",
    direction: "above",
    probability_percent: 65,
    horizon_sessions: 20,
    base_rate_text: "54.3% of 1,300 cases, from days with Trend.",
    base_rate: {
      percent: 54.3,
      cases: 1300,
      past_days: "Trend",
      fallback: false,
    },
    difference_from_base_rate: "The order speaks for more.",
  },
  decided_on: "2027-01-21",
  state: "waiting",
  result: "not known yet",
  price_return: null,
  not_counted: null,
}

export const SAMPLE_OUTLOOK: LoggedOutlook = {
  ...OUTLOOK,
  model: null,
  is_sample: true,
  not_counted: { reason: "sample", mark: "SAMPLE", text: "By code." },
}

export function fakeOutlooks(
  items: LoggedOutlook[],
  total = items.length
): LoggedOutlooks {
  return { total, items, empty: total === 0 ? "No outlook is logged." : null }
}

/** An entry with the outlook of a model, after five sessions. */
export const ENTRY: HistoryEntry = {
  id: 1,
  scan_date: "2026-12-14",
  logged_at: "2026-12-14T22:00:00Z",
  group: "top stock",
  source: FROM_A_RUN,
  close: 44.02,
  best_strategy: "medium_term",
  ratings: [
    {
      id: "long_term",
      name: "Long-term",
      base: 66.8,
      final: 56.8,
      color: "rgb(1, 2, 3)",
      signs_only: false,
    },
    {
      id: "medium_term",
      name: "Medium-term",
      base: 81,
      final: 71,
      color: "rgb(4, 5, 6)",
      signs_only: false,
    },
  ],
  adjustment: -10,
  not_rated: [],
  signals: ["T1"],
  warnings: null,
  outlook: {
    ...OUTLOOK,
    outlook: { ...OUTLOOK.outlook, horizon_sessions: 5 },
    state: "came_true",
    result: "came true",
    price_return: 0.021,
  },
  no_outlook: null,
  outcomes: [
    {
      horizon: 5,
      decided_on: "2026-12-21",
      is_waiting: false,
      price_return: 0.021,
      text: null,
    },
    {
      horizon: 20,
      decided_on: "2027-01-14",
      is_waiting: true,
      price_return: null,
      text: "not known yet",
    },
    {
      horizon: 60,
      decided_on: "2027-03-12",
      is_waiting: false,
      price_return: null,
      text: "will stay unknown, the prices end",
    },
  ],
}

export function fakeHistory(
  ticker: string,
  entries: HistoryEntry[],
  total = entries.length
): StockHistory {
  return {
    ticker,
    total,
    entries,
    empty: total === 0 ? "Nothing is logged about this stock." : null,
  }
}
