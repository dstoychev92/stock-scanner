/** Alerts with invented numbers, one for each thing that the screens of the alerts show. */

import type {
  Alert,
  AlertCounts,
  AlertLevel,
  AlertLog,
  AlertRule,
  Alerts,
  AlertShort,
  AlertTriggerFigures,
  LoggedAlert,
  Meta,
} from "@/api/types"

export const ALERT_LEVELS: Meta["alert_levels"] = [
  { id: "serious", name: "Serious", description: "Broken by its own rule." },
  { id: "warning", name: "Warning", description: "The picture got worse." },
  { id: "notice", name: "Notice", description: "Something to know about." },
  { id: "plan", name: "Plan event", description: "This is no bad news." },
]

const NOTES = ["Computed by fixed rules.", "Decision support, not advice."]

export const NONE_UNSEEN: AlertCounts = {
  unseen: 0,
  by_level: { serious: 0, warning: 0, notice: 0, plan: 0 },
}

function alert(values: Partial<Alert>): Alert {
  return {
    id: 1,
    ticker: "AAA",
    name: "Alpha Works",
    position_id: 11,
    opened_on: "2026-12-01",
    trigger: "stop_reached",
    trigger_name: "Stop-loss reached",
    kind: "trouble",
    level: "serious",
    happened_on: "2026-12-08",
    first_logged_on: "2026-12-09",
    sentence: "The stop-loss of 95.00 was reached.",
    facts: [],
    action: {
      kind: "consider_selling",
      name: "Consider selling",
      text: "Consider selling: the trade ends at its stop-loss.",
    },
    past: null,
    is_current: true,
    ended_on: null,
    end_reason: null,
    end_text: null,
    seen_at: null,
    ...values,
  }
}

const SEEN_AT = "2026-12-20T10:00:00Z"

export const STOP = alert({})
export const SIGN = alert({
  id: 2,
  trigger: "new_warning_sign",
  trigger_name: "New warning sign",
  level: "warning",
  happened_on: "2026-12-15",
  sentence: "The warning sign “Downtrend” has been active.",
  past: "In the past, 20 sessions after this sign: +0.30%, 400 cases.",
})
/** The serious alert of CCC was seen already. */
export const EXIT = alert({
  id: 3,
  ticker: "CCC",
  name: "Gamma Goods",
  position_id: 13,
  trigger: "uptrend_lost",
  trigger_name: "Uptrend lost",
  happened_on: "2026-12-18",
  seen_at: SEEN_AT,
})
export const INDEX = alert({
  id: 4,
  ticker: "CCC",
  name: "Gamma Goods",
  position_id: 13,
  trigger: "weaker_than_index",
  trigger_name: "Weaker than the index",
  level: "notice",
})
export const SELL_LEVEL = alert({
  id: 5,
  ticker: "DDD",
  name: "Delta Data",
  position_id: 14,
  trigger: "sell_level_reached",
  trigger_name: "Sell level reached",
  kind: "plan",
  level: "plan",
  happened_on: "2026-12-21",
})
/** Newer than the stop-loss of AAA. */
export const FALL = alert({
  id: 6,
  ticker: "EEE",
  name: "Epsilon Energy",
  position_id: 15,
  trigger: "large_fall",
  trigger_name: "Large fall on high volume",
  happened_on: "2026-12-19",
})
export const MARKET_ALERT = alert({
  id: 7,
  ticker: null,
  name: "The whole market",
  position_id: null,
  opened_on: null,
  trigger: "market_turned_down",
  trigger_name: "Weak market",
  level: "notice",
})

function rule(
  level: AlertLevel,
  trigger: AlertRule["trigger"],
  name: string
): AlertRule {
  return {
    trigger,
    name,
    kind: level === "plan" ? "plan" : "trouble",
    level,
    level_name: level,
    occurrence: "event",
    rule: `The rule of ${name}.`,
    duration: `How long ${name} counts.`,
    action: {
      kind: "keep_watching",
      name: "Keep watching",
      text: `Keep watching: look at ${name}.`,
    },
  }
}

/** No position is open. */
export const NO_ALERTS: Alerts = {
  scan_date: "2026-12-21",
  checked_on: null,
  counts: NONE_UNSEEN,
  groups: ALERT_LEVELS.map(({ id: level, name, description }) => ({
    level,
    name,
    description,
    alerts: [],
  })),
  market: null,
  has_positions: false,
  not_checked: [],
  not_checked_for_all: [],
  rules: [
    rule("serious", "stop_reached", "Stop-loss reached"),
    rule("warning", "new_warning_sign", "New warning sign"),
    rule("notice", "rating_fell", "Rating fell sharply"),
    rule("notice", "market_turned_down", "Weak market"),
    rule("plan", "sell_level_reached", "Sell level reached"),
  ],
  notice: null,
  empty_text: "No position is open.",
  notes: NOTES,
}

const NOT_CHECKED: Alerts["not_checked"] = [
  {
    ticker: "AAA",
    triggers: ["Rating fell sharply", "Uptrend lost"],
    reason: "Recorded after the fact.",
  },
  {
    ticker: "FFF",
    triggers: ["Earnings report soon"],
    reason: "No date is known.",
  },
]

/** Positions without a current alert. */
export const ALL_QUIET: Alerts = {
  ...NO_ALERTS,
  checked_on: "2026-12-21",
  empty_text: "There is no current alert.",
  has_positions: true,
  not_checked: NOT_CHECKED.slice(1),
  not_checked_for_all: [
    {
      triggers: ["Negative news"],
      reason: "No text by an AI model is stored.",
    },
  ],
}

/** What the server counts: all alerts that are not marked as seen. */
function countUnseen(alerts: Alert[]): AlertCounts {
  const unseen = alerts.filter(({ seen_at: at }) => at === null)
  const of = (level: AlertLevel) =>
    unseen.filter((entry) => entry.level === level).length
  return {
    unseen: unseen.length,
    by_level: {
      serious: of("serious"),
      warning: of("warning"),
      notice: of("notice"),
      plan: of("plan"),
    },
  }
}

/** The answer of the API about some alerts. */
export function fakeAlerts(alerts: Alert[]): Alerts {
  return {
    ...ALL_QUIET,
    counts: countUnseen(alerts),
    groups: ALL_QUIET.groups.map((group) => ({
      ...group,
      alerts: alerts
        .filter(({ level, ticker }) => level === group.level && ticker !== null)
        .toSorted((a, b) => b.happened_on.localeCompare(a.happened_on)),
    })),
    market: alerts.find(({ ticker }) => ticker === null) ?? null,
    not_checked: NOT_CHECKED,
    empty_text: null,
  }
}

/** Every level and kind, over several stocks, one of them seen. */
export const SOME_ALERTS = [
  STOP,
  SIGN,
  EXIT,
  INDEX,
  SELL_LEVEL,
  FALL,
  MARKET_ALERT,
]

/** An alert as it stands beside a position. */
export function shortAlert({
  id,
  trigger,
  trigger_name: name,
  level,
  happened_on,
  sentence,
  seen_at: seenAt,
}: Alert): AlertShort {
  const is_seen = seenAt !== null
  return { id, trigger, name, level, happened_on, sentence, is_seen }
}

export const NO_LOG: AlertLog = {
  entries: [],
  figures: [],
  empty_text: "No alert has been logged yet.",
  notes: NOTES,
}

function logged(
  entry: Alert,
  after5: number | null,
  after20: number | null
): LoggedAlert {
  const after = (sessions: number, date: string, change: number | null) => ({
    sessions,
    date,
    change,
    text: change === null ? "not yet" : null,
  })
  return {
    alert: entry,
    after: [after(5, "2026-12-15", after5), after(20, "2027-01-07", after20)],
  }
}

function figures(
  known: number,
  mean: number | null,
  median: number | null,
  fell: number | null,
  sessions: number
): AlertTriggerFigures["after"][number] {
  const enough = known >= 30
  return {
    sessions,
    known,
    mean_change: mean,
    median_change: median,
    fell_share: fell,
    enough_alerts: enough,
    few_text: enough ? null : "Fewer than 30 alerts: too few to judge by.",
  }
}

/** Alerts that are current, over, and over because their basis is gone. */
export const LOG: AlertLog = {
  entries: [
    logged(SIGN, null, null),
    logged(STOP, -0.031, null),
    logged(
      alert({
        id: 8,
        ticker: "BBB",
        name: "Beta Bank",
        position_id: null,
        trigger: "large_fall",
        trigger_name: "Large fall on high volume",
        is_current: false,
        ended_on: "2026-12-12",
        end_reason: "no_basis",
        end_text: "Over: its basis no longer holds.",
      }),
      0.02,
      0.05
    ),
  ],
  figures: [
    {
      trigger: "large_fall",
      name: "Large fall on high volume",
      alerts: 40,
      after: [figures(35, 0.011, 0.004, 0.4, 5), figures(3, -0.1, -0.2, 1, 20)],
    },
    {
      trigger: "stop_reached",
      name: "Stop-loss reached",
      alerts: 1,
      after: [
        figures(1, -0.031, -0.031, 1, 5),
        figures(0, null, null, null, 20),
      ],
    },
  ],
  empty_text: null,
  notes: [...NOTES, "Alerts of the same days go together."],
}
