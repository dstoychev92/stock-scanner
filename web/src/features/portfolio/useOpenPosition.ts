import { usePortfolio } from "@/api/queries"
import type { Position } from "@/api/types"

/** The open position of a stock; undefined if it is not held or not known yet. */
export function useOpenPosition(ticker: string): Position | undefined {
  const { data } = usePortfolio()
  return data?.open_positions.find((position) => position.ticker === ticker)
}
