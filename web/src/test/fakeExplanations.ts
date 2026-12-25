/** Explanations for the tests: one by the AI model, a sample, a failure and none. */

import type {
  Explanation,
  ExplanationAnswer,
  NewsSource,
  ScanRow,
} from "@/api/types"

import { type Answer, CHART, fakeNews, META, ok } from "./fakeApi"
import { noChance } from "./fakeChance"
import { noProfile } from "./fakeCompany"
import { fakePlans } from "./fakePlans"
import { fakeHistory } from "./fakeTrackRecord"

const ORDER: NewsSource = {
  headline: "Alpha wins an order",
  source: "Wire",
  date: "2026-12-18",
  link: "https://news.example/order",
}
const RUMOUR: NewsSource = {
  headline: "Talk of a share offering",
  source: "Paper",
  date: "2026-12-19",
  link: null,
}

export const BY_THE_MODEL: Explanation = {
  provider: "anthropic",
  model: "Claude Sonnet 5.6",
  answered_by: "claude-sonnet-5-6-dated",
  written_by: "Written by Claude Sonnet 5.6",
  is_sample: false,
  sample_notice: null,
  why_now: "The price came back to its average.",
  company_quality: "Sales grow faster than elsewhere.",
  what_to_expect: "Cases like this did slightly worse than the baseline.",
  outlook: {
    sentence: "65% that the close in 20 sessions is above today's close.",
    direction: "above",
    probability_percent: 65,
    horizon_sessions: 20,
    base_rate_text: "54.3% of 300 cases, from days with Trend + Pullback.",
    base_rate: {
      percent: 54.3,
      cases: 300,
      past_days: "Trend + Pullback",
      fallback: false,
    },
    difference_from_base_rate: "The order speaks for more.",
  },
  risks: ["The market is weak.", "The report is near."],
  invalidation: {
    text: "Below it the pullback has become a decline.",
    sentence: "The setup fails on a close below 1,201.46 (20-day average).",
    level: { price: 1201.456, name: "20-day average" },
  },
  news: {
    relevant: true,
    summary: "An order was won, and an offering may follow.",
    claims: [
      { text: "A large order was won.", sources: [ORDER] },
      { text: "Shares may be offered.", sources: [RUMOUR, ORDER] },
    ],
  },
  news_adjustment: {
    points: -10,
    reason: "An offering would dilute the shares.",
    source: ORDER,
  },
  ratings: [
    {
      id: "long_term",
      name: "Long-term",
      base: 78.4,
      adjustment: -10,
      final: 68.4,
      color: "rgb(6, 200, 90)",
    },
    {
      id: "medium_term",
      name: "Medium-term",
      base: 57.5,
      adjustment: -10,
      final: 47.5,
      color: "rgb(7, 200, 90)",
    },
  ],
}

/** A sample, which is about nothing but the numbers. */
export const SAMPLE: Explanation = {
  ...BY_THE_MODEL,
  provider: "sample",
  model: null,
  answered_by: "sample",
  written_by: "Sample written by code",
  is_sample: true,
  sample_notice: META.explanation.sample_notice,
  why_now: "Active signals: Uptrend.",
  news: { relevant: false, summary: "The news was not read.", claims: [] },
  news_adjustment: { points: 0, reason: "It was not read.", source: null },
}

/** An answer of the API about one stock. */
export function written(
  ticker: string,
  explanation: Explanation
): ExplanationAnswer {
  return {
    ticker,
    scan_date: "2026-12-21",
    state: "written",
    message: null,
    source: { id: "daily_run", name: "From a daily run", mark: null },
    as_of: "2026-12-21",
    created_at: "2026-12-23T14:50:00Z",
    can_write: true,
    explanation,
  }
}

/** The answer that fits what the list says about a stock. */
function answerFor({ ticker, explanation }: ScanRow): ExplanationAnswer {
  if (explanation?.state === "written") {
    return written(ticker, explanation.is_sample ? SAMPLE : BY_THE_MODEL)
  }
  const isFailed = explanation !== null
  const answer = written(ticker, SAMPLE)
  return {
    ...answer,
    state: isFailed ? "failed" : "none",
    message: isFailed ? "It could not be written: declined." : "Only the top.",
    source: isFailed ? answer.source : null,
    as_of: isFailed ? answer.as_of : null,
    created_at: isFailed ? answer.created_at : null,
    explanation: null,
  }
}

/** The endpoints about any stock, without a profile, news or history. */
export function dataEndpoints(ticker: string) {
  const path = `GET /api/stocks/${ticker}`
  return {
    [`${path}/company`]: ok(noProfile(ticker)),
    [`${path}/chart`]: ok({ ...CHART, ticker }),
    [`${path}/news`]: ok(fakeNews(ticker, 0)),
    [`${path}/history`]: ok(fakeHistory(ticker, [])),
  }
}

/** The endpoints about the rated stocks of a scan, without a chance of gain. */
export function stockEndpoints(rows: ScanRow[]) {
  return Object.assign(
    {},
    ...rows.map((row) => ({
      ...dataEndpoints(row.ticker),
      [`GET /api/stocks/${row.ticker}/explanation`]: ok(answerFor(row)),
      [`GET /api/stocks/${row.ticker}/chance`]: ok(noChance(row.ticker)),
      [`GET /api/stocks/${row.ticker}/plans`]: ok(fakePlans(row.ticker)),
    }))
  ) as Record<string, Answer>
}
