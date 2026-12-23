/** The numeric columns of the backtest tables. */

import { formatCount, formatReturn, formatShare } from "@/lib/format"

export const COLUMN_IDS = [
  "cases",
  "stocks",
  "mean_return",
  "mean_over_baseline",
  "mean_excess_return",
  "median_return",
  "positive_share",
  "beat_benchmark_share",
  "mean_drop",
  "benchmark_mean_return",
] as const

export type ColumnId = (typeof COLUMN_IDS)[number]

export interface Column {
  id: ColumnId
  name: string
  format: (value: number) => string
  /** Whether a bar shows how far a value is from zero. */
  hasBar?: boolean
}

/** All columns. The first two are known for every subject, the others need enough cases. */
export function columnsFor(benchmark: string): Column[] {
  return [
    { id: "cases", name: "Cases", format: formatCount },
    { id: "stocks", name: "Stocks", format: formatCount },
    { id: "mean_return", name: "Mean", format: formatReturn },
    {
      id: "mean_over_baseline",
      name: "vs baseline",
      format: formatReturn,
      hasBar: true,
    },
    {
      id: "mean_excess_return",
      name: `vs ${benchmark}`,
      format: formatReturn,
      hasBar: true,
    },
    { id: "median_return", name: "Median", format: formatReturn },
    { id: "positive_share", name: "Positive", format: formatShare },
    {
      id: "beat_benchmark_share",
      name: `Beat ${benchmark}`,
      format: formatShare,
    },
    { id: "mean_drop", name: "Mean largest drop", format: formatReturn },
    {
      id: "benchmark_mean_return",
      name: `${benchmark}, same days`,
      format: formatReturn,
    },
  ]
}

export function isCount(id: ColumnId): boolean {
  return id === "cases" || id === "stocks"
}
