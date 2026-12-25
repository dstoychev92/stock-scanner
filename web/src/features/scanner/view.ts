/** What the scanner page shows: its filters, order and selection, and their form in the URL. */

import type { Meta, ListOrder, SignalGroup, Strategy } from "@/api/types"

/** The columns that the table can be sorted by. "rating" is the one ranked by. */
export type SortColumn = "rating" | "ticker" | "sector" | "close" | "quality"

/** The best strategy to filter by; "none" is for the stocks that no strategy fits. */
export type StrategyFilter = Strategy | "none"

export interface ScannerView {
  rankBy: ListOrder
  sortBy: SortColumn
  descending: boolean
  /** A part of a ticker or company name. */
  search: string
  sector: string | null
  /** Only stocks with an active signal of this group. Not together with the next two. */
  group: SignalGroup | null
  /** Only stocks with this warning sign, by its id. */
  warning: string | null
  /** Only stocks without any warning sign. */
  withoutWarnings: boolean
  bestStrategy: StrategyFilter | null
  /** Applies to the rating ranked by. */
  minRating: number
  /** Only stocks with an explanation. */
  withExplanation: boolean
  showExcluded: boolean
  /** The ticker of the selected stock. */
  selected: string | null
  /** The strategy whose plan its details show; null for the one that fits it best. */
  plan: Strategy | null
  /** The tickers of the rows that show all their strategy ratings. */
  expanded: string[]
}

/** The part of the view that "Clear filters" resets. */
export const NO_FILTERS = {
  search: "",
  sector: null,
  group: null,
  warning: null,
  withoutWarnings: false,
  bestStrategy: null,
  minRating: 0,
  withExplanation: false,
} satisfies Partial<ScannerView>

/** What a choice of the best strategy offers. */
export function strategyFilters(
  meta: Meta
): { id: StrategyFilter; name: string }[] {
  return [...meta.strategies, { id: "none", name: meta.best_strategy.none }]
}

const MAX_RATING = 100
const DESCENDING_FIRST: Record<SortColumn, boolean> = {
  rating: true,
  close: true,
  quality: true,
  ticker: false,
  sector: false,
}

/** Whether a column of the table has an order of its own. */
export function isSortColumn(id: string): id is SortColumn {
  return Object.hasOwn(DESCENDING_FIRST, id)
}

export function viewFromUrl(params: URLSearchParams, meta: Meta): ScannerView {
  const sortBy = known(params.get("sort"), Object.keys(DESCENDING_FIRST))
  const direction = params.get("dir")
  const column = (sortBy as SortColumn | null) ?? "rating"
  const group =
    meta.signal_groups.find(({ id }) => id === params.get("group"))?.id ?? null
  const withoutWarnings = group === null && params.get("warnings") === "none"
  const warning = meta.signals.find(
    ({ id, kind }) => kind === "warning" && id === params.get("warning")
  )
  return {
    rankBy:
      meta.orders.find(({ id }) => id === params.get("rank"))?.id ??
      meta.default_order,
    sortBy: column,
    descending:
      direction === null ? DESCENDING_FIRST[column] : direction === "desc",
    search: params.get("q") ?? "",
    sector: params.get("sector"),
    group,
    // The three are choices of one filter, so of an address with several only one counts.
    warning: group === null && !withoutWarnings ? (warning?.id ?? null) : null,
    withoutWarnings,
    bestStrategy:
      strategyFilters(meta).find(({ id }) => id === params.get("strategy"))
        ?.id ?? null,
    minRating: parseMinRating(params.get("min") ?? ""),
    withExplanation: params.get("explained") === "1",
    showExcluded: params.get("view") === "excluded",
    selected: params.get("stock"),
    plan:
      meta.strategies.find(({ id }) => id === params.get("plan"))?.id ?? null,
    // Written with spaces, which are a plain "+" in an address.
    expanded: params.get("open")?.split(" ").filter(Boolean) ?? [],
  }
}

/** Only what differs from the defaults, so that the address stays short. */
export function viewToUrl(view: ScannerView, meta: Meta): URLSearchParams {
  const params = new URLSearchParams()
  const add = (name: string, value: string | null, isSet = value !== null) => {
    if (isSet && value !== null) params.set(name, value)
  }
  add("rank", view.rankBy, view.rankBy !== meta.default_order)
  add("sort", view.sortBy, view.sortBy !== "rating")
  add(
    "dir",
    view.descending ? "desc" : "asc",
    view.descending !== DESCENDING_FIRST[view.sortBy]
  )
  add("q", view.search, view.search !== "")
  add("sector", view.sector)
  add("group", view.group)
  add("warning", view.warning)
  add("warnings", "none", view.withoutWarnings)
  add("strategy", view.bestStrategy)
  add("min", String(view.minRating), view.minRating > 0)
  add("explained", "1", view.withExplanation)
  add("view", "excluded", view.showExcluded)
  add("stock", view.selected)
  add("plan", view.plan, view.selected !== null && view.plan !== null)
  add("open", view.expanded.join(" "), view.expanded.length > 0)
  return params
}

/** A typed minimum as a number from 0 to 100; 0, which filters nothing, if it is none. */
export function parseMinRating(text: string): number {
  const value = Number(text)
  return Number.isFinite(value) ? Math.min(Math.max(value, 0), MAX_RATING) : 0
}

/** The order after a click on a column: its usual direction, then the other one. */
export function sortedBy(
  view: ScannerView,
  column: SortColumn
): Pick<ScannerView, "sortBy" | "descending"> {
  return {
    sortBy: column,
    descending:
      view.sortBy === column ? !view.descending : DESCENDING_FIRST[column],
  }
}

/** The order after choosing a rating: another one starts with its highest. */
export function rankedBy(
  view: ScannerView,
  order: ListOrder
): Pick<ScannerView, "rankBy" | "sortBy" | "descending"> {
  const sorting =
    view.rankBy === order
      ? sortedBy(view, "rating")
      : { sortBy: "rating" as const, descending: DESCENDING_FIRST.rating }
  return { rankBy: order, ...sorting }
}

/** The expanded rows after a click on one of them. */
export function toggled(
  { expanded }: ScannerView,
  ticker: string
): Pick<ScannerView, "expanded"> {
  return {
    expanded: expanded.includes(ticker)
      ? expanded.filter((entry) => entry !== ticker)
      : [...expanded, ticker],
  }
}

function known(value: string | null, values: string[]): string | null {
  return value !== null && values.includes(value) ? value : null
}
