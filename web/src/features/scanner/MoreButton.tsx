import { useContext } from "react"

import { RowStateContext } from "./currentRow"
import { RowButton } from "./RowButton"

interface MoreButtonProps {
  ticker: string
  onOpen: (ticker: string) => void
}

/** The button at the end of a table row that opens the details of its stock. */
export function MoreButton({ ticker, onOpen }: MoreButtonProps) {
  const { isSelected } = useContext(RowStateContext)
  return (
    <RowButton
      variant="outline"
      aria-label={`More about ${ticker}`}
      aria-expanded={isSelected}
      onClick={(event) => {
        // A click on the row itself may do something else.
        event.stopPropagation()
        onOpen(ticker)
      }}
    >
      More
    </RowButton>
  )
}
