/** What the scanner page shows: its filters, order and selection, and their form in the URL. */

import type { Meta, SignalGroup, TimingVariant } from "@/api/types"

/** The columns that the table can be sorted by. "rating" is the one ranked by. */
export type SortColumn = "rating" | "ticker" | "sector" | "close" | "quality"

export interface ScannerView {
  rankBy: TimingVariant
  sortBy: SortColumn
  descending: boolean
  /** A part of a ticker or company name. */
  search: string
  sector: string | null
  group: SignalGroup | null
  /** Applies to the rating ranked by. */
  minRating: number
  /** Only stocks with an explanation. */
  withExplanation: boolean
  showExcluded: boolean
  /** The ticker of the selected stock. */
  selected: string | null
}

/** The part of the view that "Clear filters" resets. */
export const NO_FILTERS = {
  search: "",
  sector: null,
  group: null,
  minRating: 0,
  withExplanation: false,
} satisfies Partial<ScannerView>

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
  return {
    rankBy:
      meta.variants.find(({ id }) => id === params.get("rank"))?.id ??
      meta.default_variant,
    sortBy: column,
    descending:
      direction === null ? DESCENDING_FIRST[column] : direction === "desc",
    search: params.get("q") ?? "",
    sector: params.get("sector"),
    group:
      meta.signal_groups.find(({ id }) => id === params.get("group"))?.id ??
      null,
    minRating: parseMinRating(params.get("min") ?? ""),
    withExplanation: params.get("explained") === "1",
    showExcluded: params.get("view") === "excluded",
    selected: params.get("stock"),
  }
}

/** Only what differs from the defaults, so that the address stays short. */
export function viewToUrl(view: ScannerView, meta: Meta): URLSearchParams {
  const params = new URLSearchParams()
  const add = (name: string, value: string | null, isSet = value !== null) => {
    if (isSet && value !== null) params.set(name, value)
  }
  add("rank", view.rankBy, view.rankBy !== meta.default_variant)
  add("sort", view.sortBy, view.sortBy !== "rating")
  add(
    "dir",
    view.descending ? "desc" : "asc",
    view.descending !== DESCENDING_FIRST[view.sortBy]
  )
  add("q", view.search, view.search !== "")
  add("sector", view.sector)
  add("group", view.group)
  add("min", String(view.minRating), view.minRating > 0)
  add("explained", "1", view.withExplanation)
  add("view", "excluded", view.showExcluded)
  add("stock", view.selected)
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
  variant: TimingVariant
): Pick<ScannerView, "rankBy" | "sortBy" | "descending"> {
  const order =
    view.rankBy === variant
      ? sortedBy(view, "rating")
      : { sortBy: "rating" as const, descending: DESCENDING_FIRST.rating }
  return { rankBy: variant, ...order }
}

function known(value: string | null, values: string[]): string | null {
  return value !== null && values.includes(value) ? value : null
}
