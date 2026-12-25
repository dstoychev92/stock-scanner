/** What the backtest page shows, and its form in the URL. */

import { BACKTEST } from "@/app/sections"
import type { Backtest, Meta, Regime, Strategy } from "@/api/types"

import { COLUMN_IDS, type ColumnId } from "./columns"

export type Kind = "signals" | "groups" | "ratings" | "plans"

export const KINDS: { id: Kind; name: string }[] = [
  { id: "signals", name: "Signals" },
  { id: "groups", name: "Signal groups" },
  { id: "ratings", name: "Rating bands" },
  { id: "plans", name: "Plans" },
]

export interface BacktestView {
  kind: Kind
  /** In sessions. */
  horizon: number
  regime: Regime
  /** Whose plan is shown; only for the plans. */
  strategy: Strategy | null
  /** The column that the tables are sorted by; null for the usual order. */
  sortBy: ColumnId | null
  descending: boolean
}

const DEFAULT_KIND: Kind = "signals"
export const ALL_DAYS: Regime = "all"

/** The address of the rating bands for a horizon and all days. */
export function ratingBandsLink(horizon: number): string {
  return `${BACKTEST.path}?show=${"ratings" satisfies Kind}&horizon=${horizon}`
}

/** The address of the test of the plan of a strategy. */
export function planTestLink(strategy: Strategy): string {
  return `${BACKTEST.path}?show=${"plans" satisfies Kind}&strategy=${strategy}`
}

/** The horizons to choose from: ratings also have those at which only they are checked. */
export function horizonsOf(
  kind: Kind,
  { definition }: Pick<Backtest, "definition">
): number[] {
  if (kind !== "ratings") return definition.horizons
  const checked = Object.values(definition.check_horizons).flat()
  return [...new Set([...definition.horizons, ...checked])].toSorted(
    (one, other) => one - other
  )
}

export function viewFromUrl(
  params: URLSearchParams,
  { definition, regimes }: Backtest,
  { strategies }: Pick<Meta, "strategies">
): BacktestView {
  const horizon = Number(params.get("horizon"))
  const kind =
    KINDS.find(({ id }) => id === params.get("show"))?.id ?? DEFAULT_KIND
  return {
    kind,
    horizon: horizonsOf(kind, { definition }).includes(horizon)
      ? horizon
      : definition.default_horizon,
    regime: regimes.find(({ id }) => id === params.get("days"))?.id ?? ALL_DAYS,
    strategy:
      strategies.find(({ id }) => id === params.get("strategy"))?.id ??
      strategies[0]?.id ??
      null,
    sortBy: COLUMN_IDS.find((id) => id === params.get("sort")) ?? null,
    descending: params.get("dir") !== "asc",
  }
}

/** Only what differs from the defaults, so that the address stays short. */
export function viewToUrl(
  view: BacktestView,
  { definition }: Backtest
): URLSearchParams {
  const params = new URLSearchParams()
  if (view.kind !== DEFAULT_KIND) params.set("show", view.kind)
  if (view.kind === "plans") {
    if (view.strategy !== null) params.set("strategy", view.strategy)
    return params
  }
  if (view.horizon !== definition.default_horizon) {
    params.set("horizon", String(view.horizon))
  }
  if (view.regime !== ALL_DAYS) params.set("days", view.regime)
  if (view.sortBy !== null) {
    params.set("sort", view.sortBy)
    if (!view.descending) params.set("dir", "asc")
  }
  return params
}

/** The order after a click on a column: highest first, lowest first, the usual order. */
export function sortedBy(
  { sortBy, descending }: BacktestView,
  column: ColumnId
): Pick<BacktestView, "sortBy" | "descending"> {
  if (sortBy !== column) return { sortBy: column, descending: true }
  return descending
    ? { sortBy: column, descending: false }
    : { sortBy: null, descending: true }
}
