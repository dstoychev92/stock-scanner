/** What the API says about learning from results, for the tests. */

import type {
  Learning,
  LearningEvidence,
  LearningPart,
  LearningReview,
  Lesson,
  LessonProposal,
  WeightProposal,
} from "@/api/types"

const named = (name: string) => ({ name, description: `About: ${name}.` })

const TEXTS: Learning["texts"] = {
  status: named("Learning from results"),
  waiting: named("Waiting for your decision"),
  review: named("Newest review"),
  adjustment: named("News adjustment"),
  outlooks: named("Scored outlooks"),
  misses: named("Largest misses"),
  other_proposals: named("Other proposals"),
  weights: named("Parts of the ratings"),
  lessons: named("Lessons in use"),
  own_record: named("Record of the model"),
  judged_difference: named("Judged difference"),
  too_few_cases: named("too few cases"),
  too_few_dates: named("too few dates"),
  changed_weight: named("changed"),
  look_again: named("LOOK AGAIN"),
  sample: named("SAMPLE"),
}

/** Before the first review: nothing is known, and nothing was changed. */
export const NO_REVIEW: Learning = {
  title: "Learning from results",
  texts: TEXTS,
  review: null,
  no_review_text: "There is no review yet.",
  review_running: false,
  review_running_text: "A review is being made.",
  weight_proposals: [],
  lesson_proposals: [],
  waiting: 0,
  nothing_waiting_text: "No proposal waits.",
  weights: [
    {
      strategy: "short_term",
      strategy_name: "Short-term",
      part: "trigger",
      name: "Entry trigger",
      weight: 2,
      default: 2,
      is_changed: false,
    },
    {
      strategy: "medium_term",
      strategy_name: "Medium-term",
      part: "volume",
      name: "Volume",
      weight: 1,
      default: 1,
      is_changed: false,
    },
  ],
  weights_version: 0,
  weights_text: "Version 0, as in the settings file.",
  weights_versions: [],
  no_changes_text: "No weight was ever changed.",
  lessons: [],
  no_lessons_text: "No lesson has been approved yet.",
  lessons_version: 0,
  lessons_text: "Version 0, no lesson in use.",
  lessons_versions: [],
  own_record: {
    as_of: "2026-12-21",
    given: false,
    text: "Nothing: samples never count.",
    bands: [],
  },
  next_review: null,
  next_review_text: "A scan run makes it as soon as an outcome is known.",
  min_cases: 20,
  notes: ["Only patterns count.", "Nothing is applied without your approval."],
  message: null,
}

const side = (cases: number, mean: number) => ({
  cases,
  mean_return_percent: cases === 0 ? null : mean,
  gain_share: cases === 0 ? null : 0.5,
  enough_cases: cases >= 20,
})

/** Figures with these numbers of live cases. */
export function evidence(on: number, off: number): LearningEvidence {
  return {
    horizon: 20,
    live: {
      on: side(on, -3.1),
      off: side(off, -0.35),
      difference_points: -2.75,
    },
    live_dates: 12,
    enough_dates: true,
    live_judged_difference: -2.394,
    live_standard_error: 1.171,
    live_is_clear: true,
    backtest: {
      overall: {
        on: side(500, 0.58),
        off: side(500, 1.31),
        difference_points: -0.004,
      },
      years: [],
      good_years: 8,
      counted_years: 10,
    },
  }
}

const OPEN = {
  review_id: 1,
  actionable: true,
  not_actionable_text: null,
  is_waiting: true,
  decision: null,
  decision_text: null,
  decided_at: null,
}
const refused = (text: string) => ({
  ...OPEN,
  actionable: false,
  is_waiting: false,
  not_actionable_text: text,
})

export const WEIGHT: WeightProposal = {
  ...OPEN,
  ...evidence(1178, 999),
  id: 1,
  cases: 999,
  text: "Volume, medium-term: lower its weight from 1 to 0.75.",
  strategy: "medium_term",
  strategy_name: "Medium-term",
  part: "volume",
  name: "Volume",
  old_weight: 1,
  new_weight: 0.75,
  change_text: "lower its weight from 1 to 0.75",
  approve_question: "This changes the ratings from the next scan run on.",
}

/** A proposal from 19 cases on one side. */
export const FEW_WEIGHT: WeightProposal = {
  ...WEIGHT,
  ...evidence(19, 400),
  ...refused("Proposal 2 rests on only 19 cases; 20 are needed."),
  id: 2,
  cases: 19,
  strategy: "short_term",
  strategy_name: "Short-term",
  part: "trigger",
  name: "Entry trigger",
}

const CONTENT: Lesson = {
  category: "news_kind",
  category_name: "Kind of news",
  value: "analyst_rating",
  value_name: "Analyst rating",
  lesson: "Give a changed analyst rating less weight.",
  why: "Such outlooks came true less often than stated.",
  cases: 24,
  true_share: 0.4,
  mean_probability: 0.6,
  basis: "Kind of news: Analyst rating. 24 scored outlooks: 40.0% came true.",
}

export const LESSON: LessonProposal = {
  ...OPEN,
  id: 3,
  cases: 24,
  text: CONTENT.lesson,
  is_sample: false,
  content: CONTENT,
  approve_question: "The AI model is given this lesson from now on.",
}

export const FEW_LESSON: LessonProposal = {
  ...LESSON,
  ...refused("Proposal 4 rests on only 19 cases; 20 are needed."),
  id: 4,
  cases: 19,
  text: "Trust small companies less.",
  content: { ...CONTENT, cases: 19, lesson: "Trust small companies less." },
}

export const SAMPLE_LESSON: LessonProposal = {
  ...LESSON,
  ...refused("Proposal 5 is a sample and cannot be approved."),
  id: 5,
  // As many cases as anyone could ask for: a sample is still a sample.
  cases: 500,
  text: "Here would be a lesson.",
  is_sample: true,
  content: { ...CONTENT, cases: 500, lesson: "Here would be a lesson." },
}

const PART: LearningPart = {
  ...evidence(1178, 999),
  strategy: "medium_term",
  strategy_name: "Medium-term",
  part: "volume",
  name: "Volume",
  weight: 1,
  verdict: "proposed",
  verdict_name: "Change proposed",
  verdict_text: "Proposed: lower its weight from 1 to 0.75.",
  new_weight: 0.75,
  text: "All of it.",
}

const REVIEW: LearningReview = {
  id: 1,
  reviewed_at: "2026-12-21T09:00:00Z",
  first_day: "2026-09-01",
  last_day: "2026-12-21",
  backtest_as_of: "2026-12-21",
  weights_version: 0,
  lessons_version: 0,
  text: "As of 2026-12-21, on stocks logged since 2026-09-01.",
  parts: [
    {
      ...PART,
      ...evidence(19, 0),
      live_dates: 3,
      enough_dates: false,
      strategy: "short_term",
      strategy_name: "Short-term",
      horizon: 5,
      part: "trigger",
      name: "Entry trigger",
      weight: 2,
      verdict: "too_few_cases",
      verdict_name: "Too few live cases",
      verdict_text: "No proposal: only 19 live cases where it was on.",
      new_weight: null,
    },
    PART,
    {
      ...PART,
      part: "quality",
      name: "Quality",
      weight: null,
      backtest: null,
      verdict: "live_only",
      verdict_name: "Figures only",
      verdict_text: "Never a proposal: past quality is not known.",
      new_weight: null,
    },
  ],
  adjustment: {
    horizon_name: "20 sessions",
    groups: [
      {
        name: "Above zero",
        cases: 12,
        mean_return: 0.012,
        gain_share: 0.6,
        enough_cases: false,
      },
    ],
    correlations: [],
    correlation_text: "The rank correlation.",
    missing: null,
  },
  few_adjustments: named("too few cases"),
  summary: {
    cases: 43,
    true_share: 0.5,
    mean_probability: 0.6,
    text: "43 outlooks of AI models are scored.",
    categories: [
      {
        kind: "news_kind",
        kind_name: "Kind of news",
        value: "analyst_rating",
        name: "Analyst rating",
        cases: 24,
        true_share: 0.4,
        mean_probability: 0.6,
        enough_cases: true,
        news_helped: ["short_term"],
        news_did_not_help: [],
      },
      {
        kind: "sector",
        kind_name: "Sector",
        value: "Energy",
        name: "Energy",
        cases: 19,
        true_share: 0.6,
        mean_probability: 0.6,
        enough_cases: false,
        news_helped: [],
        news_did_not_help: [],
      },
    ],
    largest_misses: [
      {
        scan_date: "2026-11-02",
        ticker: "AAA",
        sentence: "80% that the close 20 sessions later is above.",
        direction: "above",
        probability_percent: 80,
        horizon_sessions: 20,
        return_percent: -7.5,
        outlook_reason: "Strong trend.",
        news_adjustment: 5,
        news_reason: "A raised target.",
      },
    ],
  },
  lessons_text: "Where the lessons come from.",
}

/** A review with proposals of every kind; two of them wait. */
export const WITH_PROPOSALS: Learning = {
  ...NO_REVIEW,
  review: REVIEW,
  no_review_text: null,
  weight_proposals: [WEIGHT, FEW_WEIGHT],
  lesson_proposals: [LESSON, FEW_LESSON, SAMPLE_LESSON],
  waiting: 2,
  nothing_waiting_text: null,
}

const DECIDED_AT = "2026-12-21T10:00:00Z"

/** After the proposed weight was approved. */
export const WEIGHT_APPROVED: Learning = {
  ...WITH_PROPOSALS,
  weight_proposals: [
    {
      ...WEIGHT,
      is_waiting: false,
      decision: "approved",
      decision_text: "approved",
      decided_at: DECIDED_AT,
    },
    FEW_WEIGHT,
  ],
  waiting: 1,
  weights: NO_REVIEW.weights.map((own) =>
    own.part === "volume" ? { ...own, weight: 0.75, is_changed: true } : own
  ),
  weights_version: 1,
  weights_text: "Version 1: 1 weight differs from the settings file.",
  weights_versions: [
    {
      version: 1,
      created_at: DECIDED_AT,
      proposal_id: 1,
      text: "Volume: weight changed from 1 to 0.75.",
      action: "approved",
      can_be_undone: true,
      undo_question: "The change of its weight is taken back.",
    },
  ],
  no_changes_text: null,
}

/** With an approved lesson whose pattern is gone, and a model that is told its record. */
export const LESSON_IN_USE: Learning = {
  ...WITH_PROPOSALS,
  lesson_proposals: [],
  waiting: 1,
  lessons: [
    {
      id: 3,
      approved_at: DECIDED_AT,
      content: CONTENT,
      needs_review: true,
      flag_text: "By now 60.0% of 40 outlooks came true.",
      remove_question: "The AI model is no longer given this lesson.",
    },
  ],
  no_lessons_text: null,
  lessons_version: 1,
  lessons_text: "Version 1, 1 lesson in use.",
  own_record: {
    as_of: "2026-12-21",
    given: true,
    text: "20 of 43 outlooks came true.",
    bands: [
      {
        horizon_sessions: 20,
        name: "60 to under 70%",
        lower: 60,
        upper: 70,
        cases: 35,
        came_true: 17,
        enough_cases: true,
      },
      {
        horizon_sessions: 60,
        name: "70 to under 80%",
        lower: 70,
        upper: 80,
        cases: 8,
        came_true: 3,
        enough_cases: false,
      },
    ],
  },
}
