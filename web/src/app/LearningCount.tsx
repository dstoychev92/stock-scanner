import { useLearningCount } from "@/api/queries"
import { formatCount } from "@/lib/format"
import { cn } from "@/lib/utils"

/** How many proposals wait for the user's decision. */
export function LearningCount({ className }: { className?: string }) {
  const { data } = useLearningCount()
  if (!data || data.waiting === 0) return null
  return (
    <span
      title="Waiting for your decision"
      className={cn(
        "inline-flex items-center rounded-xs bg-foreground px-1 text-[11px] leading-4 font-medium text-background tabular-nums",
        className
      )}
    >
      {formatCount(data.waiting)}
      <span className="sr-only"> waiting for your decision</span>
    </span>
  )
}
