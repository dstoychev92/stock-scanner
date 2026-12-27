import { useAlertCounts, useMeta } from "@/api/queries"
import type { AlertLevel } from "@/api/types"
import { WarningMark } from "@/components/SignBadge"
import { WARNING_COLORS } from "@/components/signTag"
import { formatCount } from "@/lib/format"
import { cn } from "@/lib/utils"

/** How many alerts are not marked as seen; with a triangle if a serious one is among them. */
export function AlertCount({ className }: { className?: string }) {
  const { data: counts } = useAlertCounts()
  const { data: meta } = useMeta()
  if (!counts || counts.unseen === 0) return null
  const of = (level: AlertLevel) => counts.by_level[level] ?? 0
  const hasSerious = of("serious") > 0
  const byLevel = (meta?.alert_levels ?? [])
    .filter(({ id }) => of(id) > 0)
    .map(({ id, name }) => `${name}: ${formatCount(of(id))}`)
  const title = ["Not marked as seen", ...byLevel].join("\n")
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-0.5 rounded-xs px-1 text-[11px] leading-4 font-medium tabular-nums",
        hasSerious ? WARNING_COLORS : "bg-foreground text-background",
        className
      )}
    >
      {hasSerious && <WarningMark />}
      {formatCount(counts.unseen)}
      <span className="sr-only">
        {" "}
        not marked as seen{hasSerious && ", serious ones among them"}
      </span>
    </span>
  )
}
