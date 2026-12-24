import { useScanStatus } from "@/api/queries"
import { formatCount } from "@/lib/format"

/** What the daily pipeline is doing, while it runs. */
export function ScanProgress() {
  const status = useScanStatus()
  if (status.isError || status.data?.state !== "running") return null
  const { phase_name: phase, done, total } = status.data
  const counted = done !== null && total !== null
  const count = counted ? `: ${formatCount(done)} of ${formatCount(total)}` : ""
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground tabular-nums">
      {phase}
      {count}
      <progress
        // Below this width the header has room for the words only.
        className="h-1.5 w-24 accent-foreground max-[1400px]:sr-only"
        {...(counted ? { value: done, max: total } : {})}
      />
    </label>
  )
}
