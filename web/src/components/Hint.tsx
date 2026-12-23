import type { ReactNode } from "react"

import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

interface HintProps {
  /** The explanation that appears on hover and on keyboard focus. */
  text: ReactNode
  children: ReactNode
  className?: string
}

/** Text with an explanation. The dotted line tells that there is one. */
export function Hint({ text, children, className }: HintProps) {
  return (
    <Tooltip>
      <TooltipTrigger
        className={cn(
          "cursor-help rounded-xs text-left underline decoration-dotted underline-offset-3",
          className
        )}
      >
        {children}
      </TooltipTrigger>
      <TooltipContent>{text}</TooltipContent>
    </Tooltip>
  )
}
