import type { NotCounted } from "@/api/types"
import { MARK_TAG, SAMPLE_TAG } from "@/components/markTag"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

/** The mark of a logged outlook that does not count, with the reason; a dashed one for a sample. */
export function NotCountedTag({ notCounted }: { notCounted: NotCounted }) {
  const { reason, mark, text } = notCounted
  return (
    <Tooltip>
      <TooltipTrigger
        className={cn(
          "cursor-help",
          MARK_TAG,
          reason === "sample" && SAMPLE_TAG
        )}
      >
        {mark}
      </TooltipTrigger>
      <TooltipContent>{text}</TooltipContent>
    </Tooltip>
  )
}
