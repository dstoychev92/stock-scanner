/** The figures of simulated trades: what they are called and how they are written. */

import type { ReturnFigures } from "@/api/types"
import {
  formatCount,
  formatMove,
  formatReturn,
  formatShare,
  formatWeight,
} from "@/lib/format"

export interface ReturnColumn {
  name: string
  hint?: string
  cell: (figures: ReturnFigures) => string
  className: string
}

/** What the plan and just holding are compared by. `tailShare` is the share of the worst trades. */
export function comparisonColumns(tailShare: number): ReturnColumn[] {
  const tail = formatWeight(tailShare)
  return [
    {
      name: "Purchases",
      cell: ({ trades }) => formatCount(trades),
      className: "w-22",
    },
    {
      name: "With a gain",
      cell: ({ gain_share: share }) => formatShare(share),
      className: "w-24",
    },
    {
      name: "Mean",
      cell: ({ mean_return: mean }) => formatReturn(mean),
      className: "w-20",
    },
    {
      name: "Median",
      cell: ({ median_return: median }) => formatReturn(median),
      className: "w-20",
    },
    {
      name: `Worst ${tail}`,
      hint: `The worst ${tail} of the results were at or below this.`,
      cell: ({ low_tail: low }) => formatMove(low),
      className: "w-24",
    },
    {
      name: "Worst trade",
      cell: ({ worst }) => formatMove(worst),
      className: "w-26",
    },
  ]
}

/** The same with the good end. */
export function returnColumns(tailShare: number): ReturnColumn[] {
  const tail = formatWeight(tailShare)
  return [
    ...comparisonColumns(tailShare),
    {
      name: `Best ${tail}`,
      hint: `The best ${tail} of the results were at or above this.`,
      cell: ({ high_tail: high }) => formatMove(high),
      className: "w-24",
    },
    {
      name: "Best trade",
      cell: ({ best }) => formatMove(best),
      className: "w-26",
    },
  ]
}

/** What the two sides of the comparison are called. */
export const WITH_THE_PLAN = "With the plan"
export function justHolding(sessions: number): string {
  return `Just holding ${sessions} sessions`
}
