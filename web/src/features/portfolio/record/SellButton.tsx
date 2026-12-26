import type { Position } from "@/api/types"
import { Button } from "@/components/ui/button"

import { useRecord } from "./recordContext"

interface SellButtonProps {
  position: Pick<Position, "id" | "ticker">
  /** In a table row. */
  isSmall?: boolean
}

/** Opens the form that records a sale from a position. */
export function SellButton({ position, isSmall = false }: SellButtonProps) {
  const record = useRecord()
  return (
    <Button
      size={isSmall ? "xs" : "sm"}
      variant="outline"
      aria-label={`Sell: record a sale of ${position.ticker}`}
      title="Record a sale"
      onClick={() => {
        record({ kind: "sell", position })
      }}
    >
      Sell
    </Button>
  )
}
