import type { DescribedName } from "@/api/types"
import { MARK_TAG, SAMPLE_TAG } from "@/components/markTag"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

/** A short mark beside a lesson, with what it means; a dashed one for a sample. */
export function Tag({
  mark,
  isSample = false,
}: {
  mark: DescribedName
  isSample?: boolean
}) {
  return (
    <Tooltip>
      <TooltipTrigger
        className={cn("cursor-help", MARK_TAG, isSample && SAMPLE_TAG)}
      >
        {mark.name}
      </TooltipTrigger>
      <TooltipContent>{mark.description}</TooltipContent>
    </Tooltip>
  )
}
