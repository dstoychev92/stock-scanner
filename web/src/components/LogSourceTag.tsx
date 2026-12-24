import type { LogSource } from "@/api/types"
import { MARK_TAG } from "@/components/markTag"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

/** The mark of a log entry that does not come from a daily run; nothing for all others. */
export function LogSourceTag({ source }: { source: LogSource }) {
  if (source.mark === null) return null
  return (
    <Tooltip>
      <TooltipTrigger className={cn("cursor-help", MARK_TAG)}>
        {source.mark}
      </TooltipTrigger>
      <TooltipContent>{source.name}</TooltipContent>
    </Tooltip>
  )
}
