import { useScanStatus } from "@/api/queries"
import { formatCount } from "@/lib/format"

/** What the daily pipeline is doing, while it runs. */
export function ScanProgress() {
  const status = useScanStatus()
  if (status.isError || status.data?.state !== "running") return null
  const { phase, done, total } = status.data
  const counted = done !== null && total !== null
  let text = "Rating all stocks"
  if (phase === "updating_prices") {
    text = counted
      ? `Updating prices: ${formatCount(done)} of ${formatCount(total)}`
      : "Updating prices"
  }
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground tabular-nums">
      {text}
      <progress
        className="h-1.5 w-24 accent-foreground"
        {...(counted ? { value: done, max: total } : {})}
      />
    </label>
  )
}
