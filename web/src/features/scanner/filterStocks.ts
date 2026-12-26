/** Which stocks of a scan match the filters. */

import type { ExcludedStock, ListOrder, Meta, ScanRow } from "@/api/types"

import type { ScannerView } from "./view"

// A rating of 50 may arrive as 49.999999999999: smaller differences are rounding errors.
const RATING_TOLERANCE = 1e-6

/** Whether there is an explanation to read, and not only a failed attempt. */
export function hasExplanation(row: ScanRow): boolean {
  return row.explanation?.state === "written"
}

/** The rank of a stock in one of the orders; null for a held stock without a rank. */
export function rankBy(row: ScanRow, order: ListOrder): number | null {
  return order === "best" ? row.best.rank : row.ratings[order].rank
}

/** The place of a stock in one of the orders, which no two stocks share. */
export function positionIn(row: ScanRow, order: ListOrder): number {
  return order === "best" ? row.best.position : row.ratings[order].position
}

/** The rating that an order goes by; 0, which passes no minimum, if no strategy fits. */
function ratingBy(row: ScanRow, order: ListOrder): number {
  return order === "best" ? (row.best.rating ?? 0) : row.ratings[order].rating
}

/** Whether a rating is not below a minimum. */
export function reaches(rating: number, minimum: number): boolean {
  return rating >= minimum - RATING_TOLERANCE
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
      reaches(ratingBy(row, view.rankBy), view.minRating) &&
      (view.bestStrategy === null ||
        (row.best.strategy ?? "none") === view.bestStrategy) &&
      (!view.withExplanation || hasExplanation(row)) &&
      (view.group === null || row.signals.some((id) => inGroup.has(id))) &&
      (view.warning === null || (row.warnings ?? []).includes(view.warning)) &&
      // Of a scan from before the warning signs nothing is known.
      (!view.withoutWarnings || row.warnings?.length === 0)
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
