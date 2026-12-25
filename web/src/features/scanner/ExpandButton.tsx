import { ChevronRight } from "lucide-react"
import { useContext } from "react"

import { cn } from "@/lib/utils"

import { RowStateContext } from "./currentRow"
import { RowButton } from "./RowButton"

/**
 * The arrow at the start of a table row that expands it. It has no handler: its click reaches the
 * row, which does the same wherever it is clicked.
 */
export function ExpandButton({ ticker }: { ticker: string }) {
  const { isExpanded } = useContext(RowStateContext)
  return (
    <RowButton
      size="icon-xs"
      variant="ghost"
      aria-label={`All strategies of ${ticker}`}
      aria-expanded={isExpanded}
    >
      <ChevronRight aria-hidden className={cn(isExpanded && "rotate-90")} />
    </RowButton>
  )
}
