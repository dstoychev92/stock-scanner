import type { Meta, TradeFigures } from "@/api/types"
import { formatShare } from "@/lib/format"

/** How the trades that have ended ended: "13.8% at the sell level, 36.1% at the stop-loss". */
export function exitShares({ exit_shares: shares }: TradeFigures, meta: Meta) {
  return meta.plans.exit_reasons
    .flatMap(({ id, name }) => {
      const share = Object.entries(shares).find(
        ([reason]) => reason === id
      )?.[1]
      return share === undefined ? [] : [`${formatShare(share)} ${name}`]
    })
    .join(", ")
}
