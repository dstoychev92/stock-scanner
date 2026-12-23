/** What the two stock tables share: the TanStack Table features and column options. */

import {
  createSortedRowModel,
  metaHelper,
  rowSortingFeature,
  sortFn_basic,
  sortFn_text,
  tableFeatures,
} from "@tanstack/react-table"

import type { SortColumn } from "./view"

export interface StockColumnMeta {
  /** Classes of the header and all cells: width, alignment, when it is hidden. */
  className: string
  /** Set on columns whose header sorts the table. */
  sortBy?: SortColumn
  /** A second, smaller line in the header of a column that sorts. */
  note?: string
}

export const features = tableFeatures({
  rowSortingFeature,
  sortedRowModel: createSortedRowModel(),
  sortFns: { basic: sortFn_basic, text: sortFn_text },
  columnMeta: metaHelper<StockColumnMeta>(),
})
