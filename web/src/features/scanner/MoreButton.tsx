import { useContext } from "react"

import { Button } from "@/components/ui/button"

import { HasSelectionContext, SelectedRowContext } from "./selectedRow"

/**
 * The button at the end of a table row that opens the details of its stock. It has no handler: its
 * click reaches the row, which opens them. As long as the details of a stock are open, only the
 * button of that row is a tab stop, so that the way to them does not lead through all other rows.
 */
export function MoreButton({ ticker }: { ticker: string }) {
  const isSelected = useContext(SelectedRowContext)
  const hasSelection = useContext(HasSelectionContext)
  return (
    <Button
      size="xs"
      variant="outline"
      aria-label={`More about ${ticker}`}
      aria-expanded={isSelected}
      tabIndex={hasSelection && !isSelected ? -1 : 0}
    >
      More
    </Button>
  )
}
