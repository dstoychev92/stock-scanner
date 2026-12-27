import { useScanStatus } from "@/api/queries"
import { formatCount } from "@/lib/format"
import { cn } from "@/lib/utils"

import { BAR_WITHOUT_ROOM } from "./headerRoom"

/** What the daily pipeline is doing, while it runs. */
export function ScanProgress() {
  const status = useScanStatus()
  if (status.isError || status.data?.state !== "running") return null
  const { phase_name: phase, done, total } = status.data
  const counted = done !== null && total !== null
  const count = counted ? `: ${formatCount(done)} of ${formatCount(total)}` : ""
  return (
    <label
      title={`${phase ?? ""}${count}`}
      className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground tabular-nums"
    >
      {/* The name is cut off before the header needs a second row; the count never is. */}
      <span className="flex min-w-0 whitespace-nowrap">
        <span className="truncate">{phase}</span>
        {count}
      </span>
      <progress
        className={cn(
          "h-1.5 w-24 shrink-0 accent-foreground",
          BAR_WITHOUT_ROOM
        )}
        {...(counted ? { value: done, max: total } : {})}
      />
    </label>
  )
}
