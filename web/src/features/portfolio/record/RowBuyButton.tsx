import { RowButton } from "@/features/scanner/RowButton"

import { useRecord } from "./recordContext"

/** The button at the end of a row of the stock table that opens the form for a purchase. */
export function RowBuyButton({ ticker }: { ticker: string }) {
  const record = useRecord()
  return (
    <RowButton
      variant="ghost"
      aria-label={`Buy: record a purchase of ${ticker}`}
      title="Record a purchase"
      onClick={(event) => {
        // A click on the row itself expands it.
        event.stopPropagation()
        record({ kind: "buy", ticker })
      }}
    >
      Buy
    </RowButton>
  )
}
