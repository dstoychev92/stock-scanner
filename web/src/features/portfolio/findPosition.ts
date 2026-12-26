import type { Portfolio, Position } from "@/api/types"

/**
 * The position with one of some purchases. The id of a position is that of its first purchase, so
 * it changes when that one is deleted or gets a later date.
 */
export function findPosition(
  portfolio: Portfolio | undefined,
  purchaseIds: number[]
): Position | undefined {
  if (!portfolio) return undefined
  return [...portfolio.open_positions, ...portfolio.closed_positions].find(
    ({ purchases }) =>
      purchases.some(({ transaction_id: id }) => purchaseIds.includes(id))
  )
}
