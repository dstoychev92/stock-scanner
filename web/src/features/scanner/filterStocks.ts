/** Which stocks of a scan match the filters. */

import type { ExcludedStock, Meta, ScanRow } from "@/api/types"

import type { ScannerView } from "./view"

// A rating of 50 may arrive as 49.999999999999: smaller differences are rounding errors.
const RATING_TOLERANCE = 1e-6

/** Whether there is an explanation to read, and not only a failed attempt. */
export function hasExplanation(row: ScanRow): boolean {
  return row.explanation?.state === "written"
}

export function filterRated(
  rows: ScanRow[],
  view: ScannerView,
  meta: Meta
): ScanRow[] {
  const inGroup = new Set(
    meta.signals.filter(({ group }) => group === view.group).map(({ id }) => id)
  )
  return filterMembers(rows, view).filter(
    (row) =>
      row.ratings[view.rankBy].buy >= view.minRating - RATING_TOLERANCE &&
      (!view.withExplanation || hasExplanation(row)) &&
      (view.group === null || row.signals.some((id) => inGroup.has(id)))
  )
}

export function filterExcluded(
  stocks: ExcludedStock[],
  view: ScannerView
): ExcludedStock[] {
  return filterMembers(stocks, view)
}

/** The filters that apply to every stock, rated or not. */
function filterMembers<T extends ScanRow | ExcludedStock>(
  stocks: T[],
  { search, sector }: ScannerView
): T[] {
  const text = search.trim().toLowerCase()
  return stocks.filter(
    (stock) =>
      (sector === null || stock.sector === sector) &&
      (stock.ticker.toLowerCase().includes(text) ||
        stock.name.toLowerCase().includes(text))
  )
}
