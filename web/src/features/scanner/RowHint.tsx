import { type ReactNode, useContext } from "react"

import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

import { CurrentRowContext } from "./currentRow"

interface RowHintProps {
  /** The explanation that appears on hover and on keyboard focus. */
  text: ReactNode
  /** For screen readers, if the content does not say it. */
  label?: string
  className?: string
  children: ReactNode
}

/** Something in a table row with an explanation. Only the current row has tab stops. */
export function RowHint({ text, label, className, children }: RowHintProps) {
  const isInCurrentRow = useContext(CurrentRowContext)
  return (
    <Tooltip>
      <TooltipTrigger
        aria-label={label}
        tabIndex={isInCurrentRow ? 0 : -1}
        className={cn("cursor-pointer rounded-xs", className)}
      >
        {children}
      </TooltipTrigger>
      <TooltipContent>
        <div>{text}</div>
      </TooltipContent>
    </Tooltip>
  )
}
